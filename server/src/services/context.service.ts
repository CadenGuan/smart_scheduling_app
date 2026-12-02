import { userQueries } from '../db/queries/userQueries.js';
import { progressQueries } from '../db/queries/progressQueries.js';
import { conversationQueries } from '../db/queries/conversationQueries.js';
import { scheduleQueries } from '../db/queries/scheduleQueries.js';
import { CalendarService } from './calendar.service.js';
import { normalizeGeStatus } from 'shared';

export interface PendingGeInterrupt {
  kind: 'GE_PREFERENCE';
  originalPrompt: string;
  desiredGeCount: number;
  remainingGes: string[];
  createdAt: string;
}

export interface AssembledContext {
  student: {
    userId: string;
    name: string;
    email: string;
    standing: string;
    major: string;
    minor?: string | null;
  };
  preferences: {
    targetTerm?: string;
    targetCredits: number;
    geStatus: any;
    majorRequirementsTaken: string[];
    breaksPreference: any[];
    preferredFreeDays?: string[];
    earliestStartTime?: string;
    latestEndTime?: string;
    maxBackToBackHours?: number;
    desiredGeCount: number;
    preferredTimeGapMinutes?: number | null;
    lockedCourses?: string[];
    sessionExcludedCourses?: string[];
    excludedCourses?: string[];
  };
  currentSchedule: any[];
  history: Array<{
    sender: 'USER' | 'AGENT' | 'SYSTEM';
    content: string;
    createdAt: string;
  }>;
  pendingInterrupt?: PendingGeInterrupt | null;
}

export class ContextService {
  static assembleContext(userId: string): AssembledContext {
    const user = userQueries.findUserById(userId);
    const progress = progressQueries.getProgress(userId);

    let draftAnswers: any = {};
    if (progress?.draft_answers) {
      try {
        draftAnswers = JSON.parse(progress.draft_answers);
      } catch {
        draftAnswers = {};
      }
    }

    let userPreferences: any = {};
    if (user?.preferences) {
      try {
        userPreferences = JSON.parse(user.preferences);
      } catch {
        userPreferences = {};
      }
    }

    let storedGeStatus: unknown = null;
    if (user?.ge_status) {
      try {
        storedGeStatus = JSON.parse(user.ge_status);
      } catch {
        storedGeStatus = null;
      }
    } else if (draftAnswers.geSource || draftAnswers.geCategoriesCompleted) {
      storedGeStatus = {
        source: draftAnswers.geSource,
        completed: draftAnswers.geCategoriesCompleted ?? [],
      };
    }
    const geStatus = normalizeGeStatus(storedGeStatus);

    let majorReqs: string[] = [];
    if (user?.major_requirements_taken) {
      try {
        majorReqs = JSON.parse(user.major_requirements_taken);
      } catch {
        majorReqs = [];
      }
    } else if (draftAnswers.majorRequirements) {
      majorReqs = draftAnswers.majorRequirements;
    }

    let breaks: any[] = [];
    if (user?.breaks_preference) {
      try {
        const parsed = JSON.parse(user.breaks_preference);
        breaks = Array.isArray(parsed) ? parsed : [];
      } catch {
        breaks = [];
      }
    } else if (draftAnswers.breaks) {
      breaks = draftAnswers.breaks;
    }

    if (
      userPreferences.breaks &&
      Array.isArray(userPreferences.breaks) &&
      userPreferences.breaks.length > 0
    ) {
      breaks = userPreferences.breaks;
    }

    const targetCredits = userPreferences.targetCredits || draftAnswers.targetCredits || 15;

    // Fetch the sliding window of the last 10 messages for context continuity
    const rawHistory = conversationQueries.getSlidingWindowMessages(userId, 10);
    const history = rawHistory.map((m) => ({
      sender: m.sender,
      content: m.content,
      createdAt: m.created_at,
    }));

    let pendingInterrupt: PendingGeInterrupt | null = null;
    for (let i = rawHistory.length - 1; i >= 0; i--) {
      const msg = rawHistory[i];
      if (!msg.metadata) continue;
      try {
        const meta = JSON.parse(msg.metadata);
        if (msg.sender === 'SYSTEM' && meta?.kind === 'PREFERENCE_PIVOT') {
          pendingInterrupt = null;
          break;
        }
        if (msg.sender === 'AGENT') {
          pendingInterrupt =
            meta?.pendingInterrupt && meta.pendingInterrupt.kind === 'GE_PREFERENCE'
              ? meta.pendingInterrupt
              : null;
          break;
        }
      } catch {
        // Ignore malformed metadata JSON
      }
    }

    const rawDesiredGe = userPreferences.desiredGeCount ?? draftAnswers.desiredGeCount;
    const desiredGeCount =
      geStatus.remaining.length === 0 ? 0 : typeof rawDesiredGe === 'number' ? rawDesiredGe : 1;
    const preferredTimeGapMinutes =
      userPreferences.preferredTimeGapMinutes ?? draftAnswers.preferredTimeGapMinutes ?? null;

    let currentSchedule: any[] = [];
    try {
      const savedSchedule = scheduleQueries.getScheduleByUserId(userId);
      const preview = CalendarService.getPreview(userId);
      const busyPreviewEvents = (preview?.events || []).filter(
        (e) => e.type === 'GOOGLE_CALENDAR_BUSY' && e.id !== 'gcal-work-shift'
      );

      if (savedSchedule.length > 0) {
        const dayExpand: Record<string, string> = {
          M: 'Monday',
          Tu: 'Tuesday',
          W: 'Wednesday',
          Th: 'Thursday',
          F: 'Friday',
        };
        currentSchedule = savedSchedule.map((item) => ({
          id: item.id,
          code: item.courseCode,
          courseCode: item.courseCode,
          title: item.title,
          type: item.isImported ? 'GOOGLE_CALENDAR_BUSY' : 'MAJOR',
          days: String(item.days || '')
            .split(',')
            .map((d) => dayExpand[d.trim()] || d.trim())
            .filter(Boolean),
          startTime: item.startTime,
          endTime: item.endTime,
          isImported: item.isImported,
        }));
        for (const busy of busyPreviewEvents) {
          if (!currentSchedule.some((ev) => ev.id === busy.id)) {
            currentSchedule.push(busy);
          }
        }
      } else if (preview && preview.events && preview.events.length > 0) {
        currentSchedule = preview.events.filter(
          (e) => e.type !== 'GOOGLE_CALENDAR_BUSY' || e.id !== 'gcal-work-shift'
        );
      }
    } catch {
      currentSchedule = [];
    }

    return {
      student: {
        userId,
        name: user?.name || 'UCSC Student',
        email: user?.email || '',
        standing: user?.standing || 'Junior',
        major: user?.major || 'Computer Science B.S.',
        minor: user?.minor || null,
      },
      preferences: {
        targetTerm: userPreferences.targetTerm || draftAnswers.targetTerm || 'Winter 2027',
        targetCredits,
        geStatus,
        majorRequirementsTaken: majorReqs,
        breaksPreference: breaks,
        preferredFreeDays: userPreferences.preferredFreeDays || [],
        earliestStartTime: userPreferences.earliestStartTime,
        latestEndTime: userPreferences.latestEndTime,
        maxBackToBackHours: userPreferences.maxBackToBackHours,
        desiredGeCount,
        preferredTimeGapMinutes,
        lockedCourses: Array.isArray(userPreferences.lockedCourses)
          ? userPreferences.lockedCourses
          : [],
        sessionExcludedCourses: Array.isArray(userPreferences.sessionExcludedCourses)
          ? userPreferences.sessionExcludedCourses
          : [],
        excludedCourses: Array.isArray(userPreferences.excludedCourses)
          ? userPreferences.excludedCourses
          : [],
      },
      currentSchedule,
      history,
      pendingInterrupt,
    };
  }
}
