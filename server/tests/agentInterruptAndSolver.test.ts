import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest';
import request from 'supertest';
import { v4 as uuidv4 } from 'uuid';
import { app } from '../src/app.js';
import { scheduleQueries } from '../src/db/queries/scheduleQueries.js';
import { calendarQueries } from '../src/db/queries/calendarQueries.js';
import { userQueries } from '../src/db/queries/userQueries.js';
import { AgentService } from '../src/services/agent.service.js';

async function registerStudent(): Promise<{ token: string; userId: string }> {
  const res = await request(app)
    .post('/api/auth/register')
    .send({
      email: `us2t1-${uuidv4()}@ucsc.edu`,
      password: 'Password123!',
      name: 'Sammy Solver',
      standing: 'Junior',
      major: 'Computer Science B.S.',
    });
  return { token: res.body.data.token, userId: res.body.data.user.userId };
}

describe('US-2-T-1 Agent Interrupt Metadata & Conditional Solver Persistence', () => {
  let token: string;
  let userId: string;

  beforeEach(async () => {
    ({ token, userId } = await registerStudent());
    scheduleQueries.createScheduleEvent(userId, {
      courseCode: 'CSE 20',
      title: 'CSE 20: Beginning Programming in Python',
      description: 'Location: EarthSci B206',
      days: 'M,W,F',
      startTime: '09:00',
      endTime: '10:05',
      startDate: '2027-01-04',
      endDate: '2027-03-19',
      isImported: false,
    });
    calendarQueries.saveUserCalendarEvents(userId, 'Winter 2027', [
      {
        id: 'cse-20-01',
        code: 'CSE 20',
        title: 'CSE 20: Beginning Programming in Python',
        department: 'CSE',
        level: 'LOWER',
        type: 'MAJOR',
        instructor: 'Staff',
        location: 'EarthSci B206',
        days: ['Monday', 'Wednesday', 'Friday'],
        startTime: '09:00',
        endTime: '10:05',
        color: '#00B4DB',
        credits: 5,
        term: 'Winter 2027',
      },
    ]);
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('does NOT overwrite existing user_schedule or calendar when solver returns INFEASIBLE', async () => {
    vi.spyOn(AgentService, 'queryAgent').mockResolvedValue({
      response: 'No valid schedule could include CSE 199 because it is not offered.',
      toolCalls: [
        {
          tool: 'solve_schedule_tool',
          output: JSON.stringify({
            status: 'INFEASIBLE',
            proposedCourses: [],
            totalCredits: 0,
            reason: 'Required course CSE 199 is not offered in the active catalog.',
          }),
        },
      ],
      metadata: { model: 'gemini-3-flash-preview', pendingInterrupt: null },
      proposedCourses: [],
    });

    const res = await request(app)
      .post('/api/agent/chat')
      .set('Authorization', `Bearer ${token}`)
      .send({ prompt: 'I want to take CSE 199' });

    expect(res.status).toBe(200);
    const savedSchedule = scheduleQueries.getScheduleByUserId(userId);
    expect(savedSchedule).toHaveLength(1);
    expect(savedSchedule[0].courseCode).toBe('CSE 20');
    const savedEvents = calendarQueries.getUserCalendarEvents(userId, 'Winter 2027');
    expect(savedEvents).toHaveLength(1);
    expect(savedEvents[0].id).toBe('cse-20-01');
  });

  it('persists new schedule to user_schedule and user_calendar_events when solver succeeds (OPTIMAL)', async () => {
    const newCourse = {
      id: 'cse-101-01',
      code: 'CSE 101',
      title: 'CSE 101: Introduction to Data Structures and Algorithms',
      department: 'CSE',
      level: 'UPPER' as const,
      type: 'MAJOR' as const,
      instructor: 'Harrison, David',
      location: 'Kresge Acad 3105',
      days: ['Monday', 'Wednesday', 'Friday'] as const,
      startTime: '12:00',
      endTime: '13:05',
      color: '#00B4DB',
      credits: 5,
      term: 'Winter 2027',
    };

    vi.spyOn(AgentService, 'queryAgent').mockResolvedValue({
      response: 'Here is your optimized schedule including CSE 101.',
      toolCalls: [
        {
          tool: 'solve_schedule_tool',
          output: JSON.stringify({
            status: 'OPTIMAL',
            proposedCourses: [newCourse],
            totalCredits: 5,
            reason: null,
          }),
        },
      ],
      metadata: { model: 'gemini-3-flash-preview', pendingInterrupt: null },
      proposedCourses: [newCourse as any],
    });

    const res = await request(app)
      .post('/api/agent/chat')
      .set('Authorization', `Bearer ${token}`)
      .send({ prompt: 'I want to take CSE 101' });

    expect(res.status).toBe(200);
    const savedSchedule = scheduleQueries.getScheduleByUserId(userId);
    expect(savedSchedule).toHaveLength(1);
    expect(savedSchedule[0].courseCode).toBe('CSE 101');
    const savedEvents = calendarQueries.getUserCalendarEvents(userId, 'Winter 2027');
    expect(savedEvents).toHaveLength(1);
    expect(savedEvents[0].id).toBe('cse-101-01');
  });

  it('persists and forwards metadata.pendingInterrupt across multi-turn POST /api/agent/chat', async () => {
    const querySpy = vi.spyOn(AgentService, 'queryAgent');
    const pendingPayload = {
      kind: 'GE_PREFERENCE' as const,
      originalPrompt: 'Generate a schedule',
      desiredGeCount: 1,
      remainingGes: ['TA', 'PE'],
      createdAt: new Date().toISOString(),
    };

    // Turn 1: Agent triggers GE_PREFERENCE interrupt
    querySpy.mockResolvedValueOnce({
      response: 'Do you have any GE course preferences or topics for this quarter?',
      toolCalls: [],
      metadata: { model: 'gemini-3-flash-preview', pendingInterrupt: pendingPayload },
      proposedCourses: [],
    });

    const turn1 = await request(app)
      .post('/api/agent/chat')
      .set('Authorization', `Bearer ${token}`)
      .send({ prompt: 'Generate a schedule' });

    expect(turn1.status).toBe(200);
    expect(turn1.body.data.agentMessage.metadata.pendingInterrupt).toEqual(pendingPayload);

    // Turn 2: Student replies with Harry Potter GE topic; ContextService passes pendingInterrupt cleanly
    const litCourse = {
      id: 'lit-65-01',
      code: 'LIT 65',
      title: 'LIT 65: Studies in Modern Fantasy',
      department: 'LIT',
      level: 'LOWER' as const,
      type: 'GE' as const,
      instructor: 'Rowling, J.',
      location: 'Cowell 134',
      days: ['Monday', 'Wednesday', 'Friday'] as const,
      startTime: '13:20',
      endTime: '14:25',
      color: '#F9CA24',
      credits: 5,
      term: 'Winter 2027',
    };

    querySpy.mockResolvedValueOnce({
      response: 'I found LIT 65 covering Harry Potter and scheduled it.',
      toolCalls: [
        {
          tool: 'solve_schedule_tool',
          output: JSON.stringify({
            status: 'OPTIMAL',
            proposedCourses: [litCourse],
            totalCredits: 5,
            reason: null,
          }),
        },
      ],
      metadata: { model: 'gemini-3-flash-preview', pendingInterrupt: null },
      proposedCourses: [litCourse as any],
    });

    const turn2 = await request(app)
      .post('/api/agent/chat')
      .set('Authorization', `Bearer ${token}`)
      .send({ prompt: 'I want a GE about Harry Potter' });

    expect(turn2.status).toBe(200);
    expect(turn2.body.data.agentMessage.metadata.pendingInterrupt).toBeNull();
    // Verify Express passed pendingInterrupt from Turn 1 into AgentService.queryAgent on Turn 2
    expect(querySpy).toHaveBeenCalledTimes(2);
    const secondCallContext = querySpy.mock.calls[1][1];
    expect(secondCallContext.pendingInterrupt).toEqual(pendingPayload);
  });

  it('replaces previously generated schedule across user_schedule and user_calendar_events on new solve while keeping imported GCal events', async () => {
    const email = `replace-${Date.now()}@ucsc.edu`;
    const reg = await request(app).post('/api/auth/register').send({
      email,
      password: 'Password123!',
      name: 'Replace Tester',
      standing: 'Junior',
      major: 'Computer Science B.S.',
    });
    const token = reg.body.data.token;
    const userId = reg.body.data.user.userId;

    // Seed original generated classes plus an imported Google Calendar busy event
    scheduleQueries.createScheduleEvent(userId, {
      courseCode: 'BIOL 26',
      title: 'BIOL 26: Old Seminar',
      days: 'W',
      startTime: '17:20',
      endTime: '18:55',
      startDate: '2027-01-04',
      endDate: '2027-03-19',
      isImported: false,
    });
    const busyItem = scheduleQueries.createScheduleEvent(userId, {
      courseCode: 'BUSY',
      title: 'Lunch Break',
      days: 'M,W,F',
      startTime: '12:00',
      endTime: '13:00',
      startDate: '2027-01-04',
      endDate: '2027-03-19',
      isImported: true,
    });

    const cse20 = {
      id: 'cse-20-01',
      code: 'CSE 20',
      title: 'CSE 20: Beginning Programming in Python',
      department: 'CSE',
      level: 'LOWER' as const,
      type: 'MAJOR' as const,
      instructor: 'Staff',
      location: 'Kresge 327',
      days: ['Monday', 'Wednesday', 'Friday'] as const,
      startTime: '13:20',
      endTime: '14:25',
      color: '#00B4DB',
      credits: 5,
      term: 'Winter 2027',
    };

    vi.spyOn(AgentService, 'queryAgent').mockResolvedValueOnce({
      response: 'Generated your replacement schedule.',
      toolCalls: [
        {
          tool: 'solve_schedule_tool',
          output: JSON.stringify({
            status: 'OPTIMAL',
            proposedCourses: [cse20],
            totalCredits: 5,
            reason: null,
          }),
        },
      ],
      metadata: { pendingInterrupt: null },
      proposedCourses: [cse20 as any],
    });

    const chatRes = await request(app)
      .post('/api/agent/chat')
      .set('Authorization', `Bearer ${token}`)
      .send({ prompt: 'I want a new schedule' });

    expect(chatRes.status).toBe(200);
    const updatedSched = scheduleQueries.getScheduleByUserId(userId);
    const updatedCodes = updatedSched.map((s) => s.courseCode);
    expect(updatedCodes).not.toContain('BIOL 26');
    expect(updatedCodes).toContain('CSE 20');
    expect(updatedSched.some((s) => s.id === busyItem.id)).toBe(true);

    const calEvents = calendarQueries.getUserCalendarEvents(userId);
    expect(calEvents.map((e) => e.id)).not.toContain('biol-26-01');
    expect(calEvents.map((e) => e.id)).toContain('cse-20-01');
  });

  it('persists majorRequirementsTaken via PUT /api/users/:id and additional_completed_courses from solver chat', async () => {
    const email = `taken-${Date.now()}@ucsc.edu`;
    const reg = await request(app).post('/api/auth/register').send({
      email,
      password: 'Password123!',
      name: 'Taken Courses Tester',
      standing: 'Junior',
      major: 'Computer Science B.S.',
    });
    const token = reg.body.data.token;
    const userId = reg.body.data.user.userId;

    const putRes = await request(app)
      .put(`/api/users/${userId}`)
      .set('Authorization', `Bearer ${token}`)
      .send({ majorRequirementsTaken: ['cse 12', 'CSE 16', 'cse 12'] });
    expect(putRes.status).toBe(200);
    expect(putRes.body.data.majorRequirementsTaken).toEqual(['CSE 12', 'CSE 16']);

    const cse30 = {
      id: 'cse-30-01',
      code: 'CSE 30',
      title: 'CSE 30: Programming Abstractions',
      department: 'CSE',
      level: 'LOWER' as const,
      type: 'MAJOR' as const,
      instructor: 'Staff',
      location: 'Classroom Unit 2',
      days: ['Monday', 'Wednesday', 'Friday'] as const,
      startTime: '10:00',
      endTime: '11:05',
      color: '#00B4DB',
      credits: 5,
      term: 'Winter 2027',
    };

    vi.spyOn(AgentService, 'queryAgent').mockResolvedValueOnce({
      response: 'Added CSE 20 to completed courses and scheduled CSE 30.',
      toolCalls: [
        {
          tool: 'solve_schedule_tool',
          args: { additional_completed_courses: ['CSE 20'] },
          output: JSON.stringify({
            status: 'OPTIMAL',
            proposedCourses: [cse30],
            totalCredits: 5,
            reason: null,
          }),
        },
      ],
      metadata: { pendingInterrupt: null },
      proposedCourses: [cse30 as any],
    });

    const chatRes = await request(app)
      .post('/api/agent/chat')
      .set('Authorization', `Bearer ${token}`)
      .send({ prompt: 'I took CSE 20, generate a new schedule' });
    expect(chatRes.status).toBe(200);

    const profileRes = await request(app)
      .get(`/api/users/${userId}`)
      .set('Authorization', `Bearer ${token}`);
    expect(profileRes.body.data.majorRequirementsTaken).toEqual(['CSE 12', 'CSE 16', 'CSE 20']);
  });

  it('serves distinct LECTURE catalog courses grouped by department via GET /api/calendar/catalog-courses', async () => {
    const email = `catalog-${Date.now()}@ucsc.edu`;
    const reg = await request(app).post('/api/auth/register').send({
      email,
      password: 'Password123!',
      name: 'Catalog Tester',
      standing: 'Junior',
      major: 'Computer Science B.S.',
    });
    const token = reg.body.data.token;

    const res = await request(app)
      .get('/api/calendar/catalog-courses')
      .set('Authorization', `Bearer ${token}`);

    expect(res.status).toBe(200);
    expect(res.body.success).toBe(true);
    expect(Array.isArray(res.body.data.departments)).toBe(true);
    expect(res.body.data.departments).toContain('CSE');
    const cseList = res.body.data.coursesByDepartment.CSE;
    expect(Array.isArray(cseList)).toBe(true);
    const cseCodes = cseList.map((c: any) => c.code);
    expect(cseCodes).toContain('CSE 20');
    expect(cseCodes).toContain('CSE 30');
    expect(cseCodes).toContain('CSE 101');
  });

  it('rejects overlapping or break-conflicting POST /api/user_schedule with 409 when enforceConstraints=true and syncs preview on mutations', async () => {
    const email = `constraints-${Date.now()}@ucsc.edu`;
    const reg = await request(app).post('/api/auth/register').send({
      email,
      password: 'Password123!',
      name: 'Constraint Tester',
      standing: 'Junior',
      major: 'Computer Science B.S.',
    });
    const token = reg.body.data.token;
    const userId = reg.body.data.user.userId;

    userQueries.updateUserProfile(userId, {
      breaks_preference: JSON.stringify([
        {
          label: 'Lunch Break',
          days: ['Monday', 'Wednesday', 'Friday'],
          startTime: '12:00',
          endTime: '13:00',
        },
      ]),
      preferences: JSON.stringify({
        targetTerm: 'Winter 2027',
        targetCredits: 15,
        earliestStartTime: '09:00',
        latestEndTime: '17:00',
      }),
    });

    // Valid non-conflicting class succeeds (201) and syncs user_calendar_events
    const okRes = await request(app)
      .post('/api/user_schedule')
      .set('Authorization', `Bearer ${token}`)
      .send({
        courseCode: 'AM 10',
        title: 'AM 10: Linear Algebra for Engineers',
        days: 'M,W,F',
        startTime: '14:40',
        endTime: '15:45',
        enforceConstraints: true,
      });
    expect(okRes.status).toBe(201);
    expect(
      calendarQueries.getUserCalendarEvents(userId).some((e) => e.title.includes('AM 10'))
    ).toBe(true);

    // Lunch Break overlap rejected (409)
    const breakConflict = await request(app)
      .post('/api/user_schedule')
      .set('Authorization', `Bearer ${token}`)
      .send({
        courseCode: 'CSE 143',
        title: 'CSE 143: NLP',
        days: 'M,W,F',
        startTime: '12:00',
        endTime: '13:05',
        enforceConstraints: true,
      });
    expect(breakConflict.status).toBe(409);
    expect(breakConflict.body.error).toBe('CONSTRAINT_VIOLATION');
    expect(breakConflict.body.message).toContain('Lunch Break');

    // Time conflict against existing AM 10 rejected (409)
    const classConflict = await request(app)
      .post('/api/user_schedule')
      .set('Authorization', `Bearer ${token}`)
      .send({
        courseCode: 'STAT 80A',
        title: 'STAT 80A: Overlapping Test',
        days: 'M,W,F',
        startTime: '14:30',
        endTime: '15:35',
        enforceConstraints: true,
      });
    expect(classConflict.status).toBe(409);
    expect(classConflict.body.message).toContain('AM 10');

    // Ensure neither rejected class was inserted
    const finalCodes = scheduleQueries.getScheduleByUserId(userId).map((s) => s.courseCode);
    expect(finalCodes).toEqual(['AM 10']);
  });

  it('persists later OPTIMAL solver result even when an earlier solve_schedule_tool call in the same turn was INFEASIBLE', async () => {
    const newCourse = {
      id: 'his-80x-01',
      code: 'HIS 80X',
      title: 'HIS 80X: History of the Modern Civil Rights Movement',
      department: 'HIS',
      level: 'LOWER' as const,
      type: 'GE' as const,
      instructor: 'Cobbins-Modica',
      location: 'PhysSciences 136',
      days: ['Tuesday', 'Thursday'] as const,
      startTime: '15:20',
      endTime: '16:55',
      color: '#F9CA24',
      credits: 5,
      term: 'Winter 2027',
    };

    vi.spyOn(AgentService, 'queryAgent').mockResolvedValue({
      response: 'I have replaced CSE 20 with HIS 80X!',
      toolCalls: [
        {
          tool: 'solve_schedule_tool',
          output: JSON.stringify({
            status: 'INFEASIBLE',
            proposedCourses: [],
            totalCredits: 0,
            reason: 'Missing prerequisite(s) for HIS 121B.',
          }),
        },
        {
          tool: 'solve_schedule_tool',
          output: JSON.stringify({
            status: 'OPTIMAL',
            proposedCourses: [newCourse],
            totalCredits: 5,
            reason: null,
          }),
        },
      ],
      metadata: { model: 'gemini-3-flash-preview', pendingInterrupt: null },
      proposedCourses: [newCourse as any],
    });

    const res = await request(app)
      .post('/api/agent/chat')
      .set('Authorization', `Bearer ${token}`)
      .send({ prompt: 'Replace CSE 20 with another elective' });

    expect(res.status).toBe(200);
    const savedCodes = scheduleQueries.getScheduleByUserId(userId).map((s) => s.courseCode);
    expect(savedCodes).toEqual(['HIS 80X']);
    const savedCalIds = calendarQueries.getUserCalendarEvents(userId, 'Winter 2027').map((e) => e.id);
    expect(savedCalIds).toEqual(['his-80x-01']);
  });

  it('persists lockedCourses from update_preferences when OPTIMAL and reverts failed lock mutations on INFEASIBLE', async () => {
    // Turn 1: Lock CSE 30 with OPTIMAL solver result -> persists lockedCourses: ['CSE 30']
    vi.spyOn(AgentService, 'queryAgent').mockResolvedValueOnce({
      response: 'Added CSE 30 to your schedule.',
      toolCalls: [
        {
          tool: 'update_preferences',
          output: JSON.stringify({
            status: 'PREFERENCES_UPDATED',
            action: 'UPDATE_PREFERENCES',
            updates: { lockedCourses: ['CSE 30'] },
          }),
        },
        {
          tool: 'solve_schedule_tool',
          output: JSON.stringify({
            status: 'OPTIMAL',
            proposedCourses: [],
            totalCredits: 0,
            reason: null,
          }),
        },
      ],
      metadata: { model: 'gemini-3-flash-preview', pendingInterrupt: null },
      proposedCourses: [],
    });

    const lockRes = await request(app)
      .post('/api/agent/chat')
      .set('Authorization', `Bearer ${token}`)
      .send({ prompt: 'I want to take CSE 30' });
    expect(lockRes.status).toBe(200);
    expect(lockRes.body.data.updatedPreferences?.lockedCourses).toEqual(['CSE 30']);
    const prefsAfterLock = JSON.parse(userQueries.findById(userId)!.preferences!);
    expect(prefsAfterLock.lockedCourses).toEqual(['CSE 30']);

    // Turn 2: Next chat forwards lockedCourses: ['CSE 30'] in context.preferences;
    // an INFEASIBLE solver turn must roll back ALL update_preferences mutations from that turn
    const querySpy = vi.spyOn(AgentService, 'queryAgent').mockResolvedValueOnce({
      response: 'Adding CSE 100 exceeds your credit limit.',
      toolCalls: [
        {
          tool: 'update_preferences',
          output: JSON.stringify({
            status: 'PREFERENCES_UPDATED',
            action: 'UPDATE_PREFERENCES',
            updates: {
              lockedCourses: ['CSE 30', 'CSE 100'],
              sessionExcludedCourses: ['MATH 19B'],
              excludedCourses: ['EART 10'],
              targetCredits: 17,
            },
          }),
        },
        {
          tool: 'solve_schedule_tool',
          output: JSON.stringify({
            status: 'INFEASIBLE',
            proposedCourses: [],
            totalCredits: 0,
            reason: 'Adding CSE 100 exceeds your 15-credit limit.',
          }),
        },
      ],
      metadata: { model: 'gemini-3-flash-preview', pendingInterrupt: null },
      proposedCourses: [],
    });

    const failRes = await request(app)
      .post('/api/agent/chat')
      .set('Authorization', `Bearer ${token}`)
      .send({ prompt: 'Also add CSE 100' });
    expect(failRes.status).toBe(200);
    expect(failRes.body.data.updatedPreferences?.lockedCourses).toEqual(['CSE 30']);
    expect(querySpy.mock.calls[0]?.[2]?.preferences?.lockedCourses).toEqual(['CSE 30']);

    const prefsAfterFail = JSON.parse(userQueries.findById(userId)!.preferences!);
    expect(prefsAfterFail.lockedCourses).toEqual(['CSE 30']);
    expect(prefsAfterFail.sessionExcludedCourses ?? []).toEqual([]);
    expect(prefsAfterFail.excludedCourses ?? []).toEqual([]);
    expect(prefsAfterFail.targetCredits).toBe(15);
  });

  it('DELETE /api/agent/messages clears sessionExcludedCourses while keeping lockedCourses and excludedCourses', async () => {
    await request(app)
      .put(`/api/users/${userId}/preferences`)
      .set('Authorization', `Bearer ${token}`)
      .send({
        targetTerm: 'Winter 2027',
        targetCredits: 15,
        lockedCourses: ['CSE 100'],
        sessionExcludedCourses: ['CSE 30'],
        excludedCourses: ['EART 10'],
      });

    const clearRes = await request(app)
      .delete('/api/agent/messages')
      .set('Authorization', `Bearer ${token}`);
    expect(clearRes.status).toBe(200);
    expect(clearRes.body.data.updatedPreferences?.sessionExcludedCourses).toEqual([]);
    expect(clearRes.body.data.updatedPreferences?.lockedCourses).toEqual(['CSE 100']);

    const prefsAfterClear = JSON.parse(userQueries.findById(userId)!.preferences!);
    expect(prefsAfterClear.sessionExcludedCourses).toEqual([]);
    expect(prefsAfterClear.lockedCourses).toEqual(['CSE 100']);
    expect(prefsAfterClear.excludedCourses).toEqual(['EART 10']);
  });

  it('PUT /api/users/:id and PUT /api/users/:id/preferences persist explicit empty lockedCourses and excludedCourses arrays alongside sessionExcludedCourses', async () => {
    const putPrefsRes = await request(app)
      .put(`/api/users/${userId}/preferences`)
      .set('Authorization', `Bearer ${token}`)
      .send({
        targetTerm: 'Winter 2027',
        targetCredits: 15,
        lockedCourses: [],
        excludedCourses: [],
        sessionExcludedCourses: ['EART 10'],
      });
    expect(putPrefsRes.status).toBe(200);
    expect(putPrefsRes.body.data.lockedCourses).toEqual([]);
    expect(putPrefsRes.body.data.excludedCourses).toEqual([]);
    expect(putPrefsRes.body.data.sessionExcludedCourses).toEqual(['EART 10']);

    const putProfileRes = await request(app)
      .put(`/api/users/${userId}`)
      .set('Authorization', `Bearer ${token}`)
      .send({
        preferences: {
          targetTerm: 'Winter 2027',
          targetCredits: 15,
          lockedCourses: [],
          excludedCourses: [],
          sessionExcludedCourses: ['EART 10'],
        },
      });
    expect(putProfileRes.status).toBe(200);
    const saved = JSON.parse(userQueries.findById(userId)!.preferences!);
    expect(saved.lockedCourses).toEqual([]);
    expect(saved.excludedCourses).toEqual([]);
    expect(saved.sessionExcludedCourses).toEqual(['EART 10']);
  });
});
