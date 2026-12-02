import { Router, Response } from 'express';
import { requireAuth, AuthenticatedRequest } from '../middleware/auth.middleware.js';
import { validateBody } from '../middleware/validate.middleware.js';
import { CreateScheduleEventRequestSchema, UpdateScheduleEventRequestSchema } from 'shared';
import { scheduleQueries } from '../db/queries/scheduleQueries.js';
import { SyncEngineService } from '../services/syncEngine.service.js';
import {
  syncUserCalendarFromSchedule,
  validateScheduleEventConstraints,
} from '../services/scheduleConstraint.service.js';

const router = Router();

// GET /api/user_schedule - Retrieve schedule for current user
router.get('/', requireAuth, (req: AuthenticatedRequest, res: Response) => {
  const userId = req.user?.userId;
  if (!userId) {
    res.status(401).json({ success: false, error: 'UNAUTHORIZED' });
    return;
  }

  const items = scheduleQueries.getScheduleByUserId(userId);
  res.status(200).json({
    success: true,
    data: items,
  });
});

// POST /api/user_schedule - Add class event (Agent or internal call)
router.post(
  '/',
  requireAuth,
  validateBody(CreateScheduleEventRequestSchema),
  (req: AuthenticatedRequest, res: Response) => {
    const userId = req.user?.userId;
    if (!userId) {
      res.status(401).json({ success: false, error: 'UNAUTHORIZED' });
      return;
    }

    if (!req.body.isImported && req.body.enforceConstraints) {
      const check = validateScheduleEventConstraints(userId, req.body);
      if (!check.valid) {
        res.status(409).json({
          success: false,
          error: 'CONSTRAINT_VIOLATION',
          message: check.reason || 'Schedule constraint violation',
        });
        return;
      }
    }

    const created = scheduleQueries.createScheduleEvent(userId, req.body);
    if (!created.isImported) {
      syncUserCalendarFromSchedule(userId);
    }

    // Trigger asynchronous background sync if enabled and connected
    try {
      SyncEngineService.triggerBackgroundSync(userId);
    } catch {}

    res.status(201).json({
      success: true,
      data: created,
    });
  }
);

// PUT /api/user_schedule/:id - Update class event
router.put(
  '/:id',
  requireAuth,
  validateBody(UpdateScheduleEventRequestSchema),
  (req: AuthenticatedRequest, res: Response) => {
    const userId = req.user?.userId;
    if (!userId) {
      res.status(401).json({ success: false, error: 'UNAUTHORIZED' });
      return;
    }

    const existingItem = scheduleQueries.getScheduleEventById(req.params.id, userId);
    if (!existingItem) {
      res.status(404).json({
        success: false,
        error: 'EVENT_NOT_FOUND',
        message: 'Event not found or unauthorized',
      });
      return;
    }

    if (!existingItem.isImported && req.body.enforceConstraints) {
      const check = validateScheduleEventConstraints(
        userId,
        {
          courseCode: existingItem.courseCode,
          days: req.body.days ?? existingItem.days,
          startTime: req.body.startTime ?? existingItem.startTime,
          endTime: req.body.endTime ?? existingItem.endTime,
          isImported: existingItem.isImported,
        },
        existingItem.id
      );
      if (!check.valid) {
        res.status(409).json({
          success: false,
          error: 'CONSTRAINT_VIOLATION',
          message: check.reason || 'Schedule constraint violation',
        });
        return;
      }
    }

    const updated = scheduleQueries.updateScheduleEvent(req.params.id, userId, req.body);
    if (!updated) {
      res.status(404).json({
        success: false,
        error: 'EVENT_NOT_FOUND',
        message: 'Event not found or unauthorized',
      });
      return;
    }
    if (!updated.isImported) {
      syncUserCalendarFromSchedule(userId);
    }

    // Trigger asynchronous background sync
    try {
      SyncEngineService.triggerBackgroundSync(userId);
    } catch {}

    res.status(200).json({
      success: true,
      data: updated,
    });
  }
);

// DELETE /api/user_schedule/:id - Remove class event
router.delete('/:id', requireAuth, (req: AuthenticatedRequest, res: Response) => {
  const userId = req.user?.userId;
  if (!userId) {
    res.status(401).json({ success: false, error: 'UNAUTHORIZED' });
    return;
  }

  const existing = scheduleQueries.getScheduleEventById(req.params.id, userId);
  const deleted = scheduleQueries.deleteScheduleEvent(req.params.id, userId);
  if (!deleted) {
    res.status(404).json({
      success: false,
      error: 'EVENT_NOT_FOUND',
      message: 'Event not found or unauthorized',
    });
    return;
  }

  if (existing && !existing.isImported) {
    syncUserCalendarFromSchedule(userId);
  }

  res.status(200).json({
    success: true,
    data: {
      message: 'Schedule event removed successfully',
      id: req.params.id,
    },
  });
});

export default router;
