import { Router, Response } from 'express';
import { v4 as uuidv4 } from 'uuid';
import { asyncHandler } from '../middleware/asyncHandler.js';
import { requireAuth, AuthenticatedRequest } from '../middleware/auth.middleware.js';
import { validateBody } from '../middleware/validate.middleware.js';
import { AgentChatRequestSchema } from 'shared';
import { conversationQueries } from '../db/queries/conversationQueries.js';
import { userQueries } from '../db/queries/userQueries.js';
import { calendarQueries } from '../db/queries/calendarQueries.js';
import { scheduleQueries } from '../db/queries/scheduleQueries.js';
import { ContextService } from '../services/context.service.js';
import { AgentService } from '../services/agent.service.js';
import { CalendarService, MacroPivotResult } from '../services/calendar.service.js';
import { PreferenceSyncService } from '../services/preferenceSync.service.js';
import { syncUserCalendarFromSchedule } from '../services/scheduleConstraint.service.js';

const router = Router();

function readUserPreferences(userId: string): any | undefined {
  const userRow = userQueries.findUserById(userId);
  if (!userRow?.preferences) return undefined;
  try {
    const parsed = JSON.parse(userRow.preferences);
    return parsed && typeof parsed === 'object' ? parsed : undefined;
  } catch {
    return undefined;
  }
}

// POST /api/agent/chat
router.post(
  '/chat',
  requireAuth,
  validateBody(AgentChatRequestSchema),
  asyncHandler(async (req: AuthenticatedRequest, res: Response) => {
    const userId = req.user!.userId;
    const { prompt } = req.body;

    const userMessageId = uuidv4();
    const userCreatedAt = new Date().toISOString();

    // 1. Assemble prior context & sliding window
    const context = ContextService.assembleContext(userId);
    const sessionToken = req.headers.authorization?.replace(/^Bearer\s+/i, '');

    // 2. Persist user message
    conversationQueries.insertMessage({
      message_id: userMessageId,
      user_id: userId,
      sender: 'USER',
      content: prompt,
    });

    // 3. Query Django Agent Service
    const agentResult = await AgentService.queryAgent(prompt, context, sessionToken);

    // Inspect solver execution upfront so failed locked-course additions aren't persisted
    const solverCalls = (agentResult.toolCalls || []).filter(
      (tc: any) => tc?.tool === 'solve_schedule_tool' || tc?.tool === 'solve_schedule'
    );
    const usedOrtoolsSolver = solverCalls.length > 0;
    const parsedSolverCalls = solverCalls.map((tc: any) => {
      let status: string | undefined;
      try {
        const parsedOut = typeof tc?.output === 'string' ? JSON.parse(tc.output) : tc?.output;
        status = parsedOut?.status;
      } catch {
        // Ignore malformed solver output
      }
      return { tc, status };
    });
    const lastSuccessfulSolver = [...parsedSolverCalls]
      .reverse()
      .find((entry) => entry.status && entry.status !== 'INFEASIBLE');
    const solverToolCall = lastSuccessfulSolver?.tc ?? solverCalls[solverCalls.length - 1];
    const solverStatus =
      lastSuccessfulSolver?.status ?? parsedSolverCalls[parsedSolverCalls.length - 1]?.status;

    // 3.5 Execute server-side actions triggered by agent tool calls
    // If solver ran in this turn and ended INFEASIBLE, roll back ALL update_preferences changes.
    let schedulePivot: MacroPivotResult | undefined;
    if (
      agentResult.toolCalls &&
      Array.isArray(agentResult.toolCalls) &&
      !(usedOrtoolsSolver && solverStatus === 'INFEASIBLE')
    ) {
      for (const tc of agentResult.toolCalls) {
        if (tc.tool === 'update_preferences' || tc.tool === 'update_schedule_preferences') {
          try {
            const output = typeof tc.output === 'string' ? JSON.parse(tc.output) : tc.output;
            if (output && output.action === 'UPDATE_PREFERENCES' && output.updates) {
              const existingUser = userQueries.findUserById(userId);
              if (!existingUser) continue;
              let currentPrefs: any = {};
              if (existingUser?.preferences) {
                try {
                  currentPrefs = JSON.parse(existingUser.preferences);
                } catch {
                  currentPrefs = {};
                }
              }
              const updatedPrefs = { ...currentPrefs, ...output.updates };
              // Same pivot rules as Edit Preferences: a term/credit change clears the old schedule
              const pivot = PreferenceSyncService.applyChange(
                userId,
                existingUser,
                undefined,
                undefined,
                updatedPrefs,
                'AGENT'
              );
              if (pivot.isMacroPivot) schedulePivot = pivot;
              userQueries.updateUserProfile(userId, {
                preferences: JSON.stringify(updatedPrefs),
              });
            }
          } catch {
            // Ignore malformed tool output
          }
        }
      }
    }

    // 4. Persist agent response
    const agentMessageId = uuidv4();
    const agentCreatedAt = new Date().toISOString();

    conversationQueries.insertMessage({
      message_id: agentMessageId,
      user_id: userId,
      sender: 'AGENT',
      content: agentResult.response,
      tool_calls: agentResult.toolCalls ? JSON.stringify(agentResult.toolCalls) : null,
      metadata: agentResult.metadata ? JSON.stringify(agentResult.metadata) : null,
    });

    // 4.5 Compute calendar preview and persist if proposedCourses present (never clobber on INFEASIBLE)
    let preview;

    const mergedCompletedArgs = parsedSolverCalls
      .filter((entry) => entry.status !== 'INFEASIBLE')
      .flatMap((entry) =>
        Array.isArray(entry.tc?.args?.additional_completed_courses)
          ? entry.tc.args.additional_completed_courses
          : []
      );
    if (usedOrtoolsSolver && solverStatus !== 'INFEASIBLE' && mergedCompletedArgs.length > 0) {
      const existingUser = userQueries.findUserById(userId);
      if (existingUser) {
        let existingTaken: string[] = [];
        try {
          existingTaken = JSON.parse(existingUser.major_requirements_taken || '[]');
        } catch {
          existingTaken = [];
        }
        const mergedTaken = Array.from(
          new Set(
            [...existingTaken, ...mergedCompletedArgs]
              .map((c: any) => String(c).trim().toUpperCase())
              .filter(Boolean)
          )
        );
        userQueries.updateUserProfile(userId, {
          major_requirements_taken: JSON.stringify(mergedTaken),
        });
      }
    }

    const usedScheduleMutationTool = Boolean(
      agentResult.toolCalls?.some(
        (tc: any) => tc?.tool === 'create_class_event' || tc?.tool === 'delete_class_event'
      )
    );
    const usedCatalogSearchOnly = Boolean(
      !usedOrtoolsSolver &&
        !usedScheduleMutationTool &&
        agentResult.toolCalls?.some((tc: any) => tc?.tool === 'search_course_catalog')
    );

    if (
      usedOrtoolsSolver &&
      agentResult.proposedCourses &&
      agentResult.proposedCourses.length > 0 &&
      solverStatus !== 'INFEASIBLE'
    ) {
      const solverTerm =
        agentResult.proposedCourses.find((c) => c.term)?.term ||
        context.preferences.targetTerm ||
        'Winter 2027';
      const totalCredits = agentResult.proposedCourses.reduce(
        (sum, c) => sum + (c.credits || 0),
        0
      );
      preview = {
        term: solverTerm,
        totalCredits,
        events: agentResult.proposedCourses,
      };
      calendarQueries.deleteUserCalendarEvents(userId);
      calendarQueries.saveUserCalendarEvents(userId, preview.term, preview.events);

      // Also sync to user_schedule (authoritative source rendered by CalendarPreview)
      const existingSchedule = scheduleQueries.getScheduleByUserId(userId);
      for (const item of existingSchedule) {
        if (!item.isImported) {
          scheduleQueries.deleteScheduleEvent(item.id, userId);
        }
      }
      const dayShortMap: Record<string, string> = {
        Monday: 'M',
        Tuesday: 'Tu',
        Wednesday: 'W',
        Thursday: 'Th',
        Friday: 'F',
      };
      const termLower = solverTerm.toLowerCase();
      const [startDate, endDate] = termLower.includes('summer')
        ? ['2027-06-21', '2027-09-03']
        : termLower.includes('spring')
          ? ['2027-03-29', '2027-06-11']
          : termLower.includes('fall')
            ? ['2026-09-24', '2026-12-11']
            : ['2027-01-04', '2027-03-19'];
      for (const ev of agentResult.proposedCourses) {
        const daysStr = (ev.days || []).map((d) => dayShortMap[d] || d).join(',') || 'M';
        scheduleQueries.createScheduleEvent(userId, {
          courseCode: ev.code || 'COURSE',
          title: ev.title,
          description: ev.location ? `Location: ${ev.location}` : '',
          days: daysStr,
          startTime: ev.startTime,
          endTime: ev.endTime,
          startDate,
          endDate,
          isImported: false,
        });
      }
    } else if (usedScheduleMutationTool) {
      preview = syncUserCalendarFromSchedule(userId, context.preferences.targetTerm);
    } else if (
      !usedOrtoolsSolver &&
      !usedCatalogSearchOnly &&
      agentResult.proposedCourses &&
      agentResult.proposedCourses.length > 0
    ) {
      preview = CalendarService.getPreview(userId, undefined, agentResult.proposedCourses);
      calendarQueries.deleteUserCalendarEvents(userId);
      calendarQueries.saveUserCalendarEvents(userId, preview.term, preview.events);
    } else {
      preview = CalendarService.getPreview(userId);
    }

    // 5. Return both message envelopes and calendar preview
    res.status(200).json({
      success: true,
      data: {
        userMessage: {
          messageId: userMessageId,
          userId,
          sender: 'USER',
          content: prompt,
          createdAt: userCreatedAt,
        },
        agentMessage: {
          messageId: agentMessageId,
          userId,
          sender: 'AGENT',
          content: agentResult.response,
          toolCalls: agentResult.toolCalls || [],
          metadata: agentResult.metadata || {},
          createdAt: agentCreatedAt,
        },
        proposedCourses: agentResult.proposedCourses,
        preview,
        schedulePivot,
        updatedPreferences: readUserPreferences(userId),
        // The agent changed term/credits but didn't propose replacement courses this turn
        requiresAgentRegeneration: Boolean(
          schedulePivot?.requiresAgentRegeneration && !agentResult.proposedCourses?.length
        ),
      },
    });
  })
);

// GET /api/agent/messages
router.get(
  '/messages',
  requireAuth,
  asyncHandler(async (req: AuthenticatedRequest, res: Response) => {
    const userId = req.user!.userId;
    const limit = req.query.limit ? Math.min(Number(req.query.limit), 500) : 100;
    const rows = conversationQueries.getRecentMessages(userId, limit);

    const messages = rows.map((row) => ({
      messageId: row.message_id,
      userId: row.user_id,
      sender: row.sender,
      content: row.content,
      toolCalls: row.tool_calls ? JSON.parse(row.tool_calls) : null,
      metadata: row.metadata ? JSON.parse(row.metadata) : null,
      createdAt: row.created_at,
    }));

    res.status(200).json({
      success: true,
      data: { messages },
    });
  })
);

// DELETE /api/agent/messages
router.delete(
  '/messages',
  requireAuth,
  asyncHandler(async (req: AuthenticatedRequest, res: Response) => {
    const userId = req.user!.userId;
    conversationQueries.deleteMessagesByUserId(userId);
    calendarQueries.deleteUserCalendarEvents(userId);

    // Clear session-scoped course exclusions on Clear Chat while retaining lockedCourses and permanent excludedCourses
    const existingUser = userQueries.findUserById(userId);
    if (existingUser?.preferences) {
      try {
        const parsedPrefs = JSON.parse(existingUser.preferences);
        if (parsedPrefs && typeof parsedPrefs === 'object') {
          parsedPrefs.sessionExcludedCourses = [];
          userQueries.updateUserProfile(userId, {
            preferences: JSON.stringify(parsedPrefs),
          });
        }
      } catch {
        // Ignore malformed existing preferences JSON
      }
    }

    res.status(200).json({
      success: true,
      data: {
        message: 'Conversation history cleared successfully.',
        updatedPreferences: readUserPreferences(userId),
      },
      message: 'Conversation history cleared successfully.',
    });
  })
);

export default router;
