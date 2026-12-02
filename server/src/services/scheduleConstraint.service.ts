import { CalendarEvent, Day } from 'shared';
import { userQueries } from '../db/queries/userQueries.js';
import { scheduleQueries } from '../db/queries/scheduleQueries.js';
import { calendarQueries } from '../db/queries/calendarQueries.js';
import { catalogQueries } from '../db/queries/catalogQueries.js';

const DAY_EXPAND: Record<string, Day> = {
  M: 'Monday',
  MO: 'Monday',
  MONDAY: 'Monday',
  TU: 'Tuesday',
  T: 'Tuesday',
  TUESDAY: 'Tuesday',
  W: 'Wednesday',
  WE: 'Wednesday',
  WEDNESDAY: 'Wednesday',
  TH: 'Thursday',
  R: 'Thursday',
  THURSDAY: 'Thursday',
  F: 'Friday',
  FR: 'Friday',
  FRIDAY: 'Friday',
};

export function expandDaysList(rawDays: string | string[]): Day[] {
  const parts = Array.isArray(rawDays)
    ? rawDays
    : String(rawDays || '')
        .split(',')
        .map((s) => s.trim())
        .filter(Boolean);
  const out: Day[] = [];
  for (const part of parts) {
    const mapped = DAY_EXPAND[part.trim().toUpperCase()];
    if (mapped && !out.includes(mapped)) {
      out.push(mapped);
    }
  }
  return out;
}

function toMinutes(hhmm: string): number | null {
  const match = /^(\d{1,2}):(\d{2})$/.exec(String(hhmm || '').trim());
  if (!match) return null;
  return parseInt(match[1], 10) * 60 + parseInt(match[2], 10);
}

function timesOverlap(s1: number, e1: number, s2: number, e2: number): boolean {
  return s1 < e2 && s2 < e1;
}

export interface ScheduleConstraintCheck {
  valid: boolean;
  reason?: string;
}

/**
 * Validates a candidate non-imported schedule item against time windows, breaks,
 * Google Calendar busy blocks, and existing schedule items.
 */
export function validateScheduleEventConstraints(
  userId: string,
  candidate: {
    courseCode: string;
    days: string;
    startTime: string;
    endTime: string;
    isImported?: boolean;
  },
  ignoreEventId?: string
): ScheduleConstraintCheck {
  if (candidate.isImported) {
    return { valid: true };
  }

  const candDays = expandDaysList(candidate.days);
  const candStart = toMinutes(candidate.startTime);
  const candEnd = toMinutes(candidate.endTime);
  if (candDays.length === 0 || candStart === null || candEnd === null || candEnd <= candStart) {
    return {
      valid: false,
      reason: `Invalid meeting time/days (${candidate.days} ${candidate.startTime}-${candidate.endTime}).`,
    };
  }

  const user = userQueries.findUserById(userId);
  let prefs: Record<string, any> = {};
  let breaks: Array<Record<string, any>> = [];
  if (user?.preferences) {
    try {
      prefs = JSON.parse(user.preferences) || {};
    } catch {
      prefs = {};
    }
  }
  if (user?.breaks_preference) {
    try {
      const parsed = JSON.parse(user.breaks_preference);
      if (Array.isArray(parsed)) breaks = parsed;
    } catch {
      breaks = [];
    }
  }

  const freeDays = new Set(expandDaysList(prefs.preferredFreeDays || []));
  for (const d of candDays) {
    if (freeDays.has(d)) {
      return {
        valid: false,
        reason: `${candidate.courseCode} meets on your preferred free day (${d}).`,
      };
    }
  }

  const earliestMin = prefs.earliestStartTime ? toMinutes(prefs.earliestStartTime) : null;
  const latestMin = prefs.latestEndTime ? toMinutes(prefs.latestEndTime) : null;
  if (earliestMin !== null && candStart < earliestMin) {
    return {
      valid: false,
      reason: `${candidate.courseCode} starts at ${candidate.startTime}, before your earliest start time (${prefs.earliestStartTime}).`,
    };
  }
  if (latestMin !== null && candEnd > latestMin) {
    return {
      valid: false,
      reason: `${candidate.courseCode} ends at ${candidate.endTime}, after your latest end time (${prefs.latestEndTime}).`,
    };
  }

  for (const brk of breaks) {
    const bDays = expandDaysList(brk.days || []);
    const bStart = toMinutes(brk.startTime || brk.start_time || '');
    const bEnd = toMinutes(brk.endTime || brk.end_time || '');
    if (bStart === null || bEnd === null) continue;
    const shared = candDays.filter((d) => bDays.includes(d));
    if (shared.length > 0 && timesOverlap(candStart, candEnd, bStart, bEnd)) {
      const label = brk.label || 'scheduled break';
      return {
        valid: false,
        reason: `Time conflict: ${candidate.courseCode} (${candidate.days} ${candidate.startTime}-${candidate.endTime}) overlaps ${label} (${brk.startTime || brk.start_time}-${brk.endTime || brk.end_time}).`,
      };
    }
  }

  const candCodeUpper = candidate.courseCode.trim().toUpperCase();
  const existingSchedule = scheduleQueries.getScheduleByUserId(userId);
  for (const item of existingSchedule) {
    if (ignoreEventId && item.id === ignoreEventId) continue;
    if (!item.isImported && item.courseCode.trim().toUpperCase() === candCodeUpper) continue;

    const itemDays = expandDaysList(item.days);
    const itemStart = toMinutes(item.startTime);
    const itemEnd = toMinutes(item.endTime);
    if (itemStart === null || itemEnd === null) continue;

    const shared = candDays.filter((d) => itemDays.includes(d));
    if (shared.length > 0 && timesOverlap(candStart, candEnd, itemStart, itemEnd)) {
      return {
        valid: false,
        reason: `Time conflict: ${candidate.courseCode} (${candidate.days} ${candidate.startTime}-${candidate.endTime}) overlaps ${item.courseCode} (${item.days} ${item.startTime}-${item.endTime}).`,
      };
    }
  }

  const busyCalendarEvents = calendarQueries
    .getUserCalendarEvents(userId)
    .filter((ev) => ev.type === 'GOOGLE_CALENDAR_BUSY');
  for (const busy of busyCalendarEvents) {
    const bStart = toMinutes(busy.startTime);
    const bEnd = toMinutes(busy.endTime);
    if (bStart === null || bEnd === null) continue;
    const shared = candDays.filter((d) => (busy.days || []).includes(d));
    if (shared.length > 0 && timesOverlap(candStart, candEnd, bStart, bEnd)) {
      return {
        valid: false,
        reason: `Time conflict: ${candidate.courseCode} (${candidate.days} ${candidate.startTime}-${candidate.endTime}) overlaps ${busy.title} (${busy.startTime}-${busy.endTime}).`,
      };
    }
  }

  return { valid: true };
}

/**
 * Rebuilds user_calendar_events and returns a CalendarPreview synchronized with user_schedule.
 */
export function syncUserCalendarFromSchedule(
  userId: string,
  fallbackTerm?: string
): {
  term: string;
  totalCredits: number;
  events: CalendarEvent[];
} {
  const user = userQueries.findUserById(userId);
  let term = fallbackTerm || 'Winter 2027';
  if (user?.preferences) {
    try {
      const prefs = JSON.parse(user.preferences);
      if (prefs?.targetTerm) term = prefs.targetTerm;
    } catch {
      // keep default
    }
  }

  const creditMap = catalogQueries.getCourseCreditsMap();
  const scheduleItems = scheduleQueries.getScheduleByUserId(userId);
  const events: CalendarEvent[] = scheduleItems.map((item) => {
    const codeUpper = item.courseCode.trim().toUpperCase();
    const isDiscussion = /\bdiscussion\b/i.test(item.title);
    const credits = item.isImported || isDiscussion ? 0 : (creditMap[codeUpper] ?? 5);
    return {
      id: item.id,
      code: item.courseCode,
      title: item.title,
      department: codeUpper.split(' ')[0] || 'COURSE',
      level: 'LOWER',
      type: item.isImported ? 'GOOGLE_CALENDAR_BUSY' : 'MAJOR',
      instructor: 'Staff',
      location: item.description?.replace(/^Location:\s*/, '') || 'TBA',
      days: expandDaysList(item.days),
      startTime: item.startTime,
      endTime: item.endTime,
      color: item.isImported ? '#64748b' : '#00B4DB',
      credits,
      term,
    };
  });

  calendarQueries.deleteUserCalendarEvents(userId);
  if (events.length > 0) {
    calendarQueries.saveUserCalendarEvents(userId, term, events);
  }

  return {
    term,
    totalCredits: events.reduce((sum, ev) => sum + (ev.credits || 0), 0),
    events,
  };
}
