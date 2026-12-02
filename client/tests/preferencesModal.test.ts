import { describe, it, expect, vi, beforeEach } from 'vitest';
import React from 'react';
import { renderToString } from 'react-dom/server';
import { PreferencesModal } from '../src/components/layout/PreferencesModal';
import { UserProfile, UserPreferences } from 'shared';

const cleanHtml = (html: string) => html.replace(/<!--.*?-->/g, '');

const mockUser: UserProfile & { preferences: UserPreferences } = {
  userId: '11111111-1111-1111-1111-111111111111',
  email: 'slug@ucsc.edu',
  name: 'Sammy Slug',
  standing: 'Junior',
  major: 'Computer Science B.S.',
  minor: 'TIM',
  preferences: {
    targetTerm: 'Winter 2027',
    targetCredits: 15,
    earliestStartTime: '09:00',
    latestEndTime: '17:00',
    preferredFreeDays: ['Friday'],
    maxBackToBackHours: 3,
    desiredGeCount: 1,
    preferredTimeGapMinutes: null,
  },
};

describe('PreferencesModal Component Test Suite', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  describe('Initial State & Props Synchronization', () => {
    it('initializes state with user profile and preferences values', () => {
      const onClose = vi.fn();
      const onSave = vi.fn();

      const modal = new PreferencesModal({
        isOpen: true,
        user: mockUser,
        onClose,
        onSave,
      });

      expect(modal.state.standing).toBe('Junior');
      expect(modal.state.major).toBe('Computer Science B.S.');
      expect(modal.state.minor).toBe('TIM');
      expect(modal.state.targetTerm).toBe('Winter 2027');
      expect(modal.state.targetCredits).toBe(15);
      expect(modal.state.earliestStartTime).toBe('09:00');
      expect(modal.state.latestEndTime).toBe('17:00');
      expect(modal.state.preferredFreeDays).toEqual(['Friday']);
      expect(modal.state.maxBackToBackHours).toBe(3);
      expect(modal.state.validationError).toBeNull();
      expect(modal.state.isSaving).toBe(false);
    });

    it('falls back to default values when user or preferences are empty', () => {
      const modal = new PreferencesModal({
        isOpen: true,
        user: null,
        onClose: vi.fn(),
        onSave: vi.fn(),
      });

      expect(modal.state.standing).toBe('Junior');
      expect(modal.state.major).toBe('Computer Science B.S.');
      expect(modal.state.minor).toBe('');
      expect(modal.state.targetTerm).toBe('Winter 2027');
      expect(modal.state.targetCredits).toBe(15);
      expect(modal.state.earliestStartTime).toBe('09:00');
      expect(modal.state.latestEndTime).toBe('17:00');
      expect(modal.state.preferredFreeDays).toEqual([]);
      expect(modal.state.maxBackToBackHours).toBe(3);
    });

    it('updates internal state when props.user changes in componentDidUpdate', () => {
      const modal = new PreferencesModal({
        isOpen: true,
        user: mockUser,
        onClose: vi.fn(),
        onSave: vi.fn(),
      });

      const updatedUser: UserProfile & { preferences: UserPreferences } = {
        ...mockUser,
        standing: 'Senior',
        major: 'Cognitive Science B.S.',
        minor: 'Philosophy',
        preferences: {
          targetTerm: 'Spring 2027',
          targetCredits: 19,
          earliestStartTime: '10:00',
          latestEndTime: '16:00',
          preferredFreeDays: ['Monday', 'Wednesday'],
          maxBackToBackHours: 2,
        },
      };

      Object.defineProperty(modal, 'props', {
        value: {
          isOpen: true,
          user: updatedUser,
          onClose: vi.fn(),
          onSave: vi.fn(),
        },
        writable: true,
      });

      modal.componentDidUpdate({
        isOpen: true,
        user: mockUser,
        onClose: vi.fn(),
        onSave: vi.fn(),
      });

      expect(modal.state.standing).toBe('Senior');
      expect(modal.state.major).toBe('Cognitive Science B.S.');
      expect(modal.state.minor).toBe('Philosophy');
      expect(modal.state.targetTerm).toBe('Spring 2027');
      expect(modal.state.targetCredits).toBe(19);
      expect(modal.state.earliestStartTime).toBe('10:00');
      expect(modal.state.latestEndTime).toBe('16:00');
      expect(modal.state.preferredFreeDays).toEqual(['Monday', 'Wednesday']);
      expect(modal.state.maxBackToBackHours).toBe(2);
    });
  });

  describe('handleDayToggle', () => {
    it('adds a day to preferredFreeDays if not present and removes it if present', () => {
      const modal = new PreferencesModal({
        isOpen: true,
        user: mockUser,
        onClose: vi.fn(),
        onSave: vi.fn(),
      });

      expect(modal.state.preferredFreeDays).toEqual(['Friday']);

      // Add Monday
      modal.handleDayToggle('Monday');
      expect(modal.state.preferredFreeDays).toEqual(['Friday', 'Monday']);

      // Remove Friday
      modal.handleDayToggle('Friday');
      expect(modal.state.preferredFreeDays).toEqual(['Monday']);

      // Toggle Monday back off
      modal.handleDayToggle('Monday');
      expect(modal.state.preferredFreeDays).toEqual([]);
    });
  });

  describe('Validation & Submission', () => {
    it('flags an error and prevents saving if earliestStartTime > latestEndTime', async () => {
      const onSave = vi.fn();
      const onClose = vi.fn();

      const modal = new PreferencesModal({
        isOpen: true,
        user: mockUser,
        onClose,
        onSave,
      });

      modal.state = {
        ...modal.state,
        earliestStartTime: '16:00',
        latestEndTime: '10:00',
      };

      const preventDefault = vi.fn();
      await modal.handleSave({ preventDefault } as any);

      expect(preventDefault).toHaveBeenCalled();
      expect(modal.state.validationError).toBe(
        'Earliest start time must not be later than latest end time.'
      );
      expect(onSave).not.toHaveBeenCalled();
      expect(onClose).not.toHaveBeenCalled();
    });

    it('submits atomic updates and closes modal on valid input', async () => {
      const onSave = vi.fn().mockResolvedValue(undefined);
      const onClose = vi.fn();

      const modal = new PreferencesModal({
        isOpen: true,
        user: mockUser,
        onClose,
        onSave,
      });

      modal.state = {
        ...modal.state,
        standing: 'Senior',
        major: 'Computer Science B.S.',
        minor: 'Robotics',
        targetTerm: 'Spring 2027',
        targetCredits: 18,
        earliestStartTime: '08:00',
        latestEndTime: '18:00',
        preferredFreeDays: ['Tuesday', 'Thursday'],
        maxBackToBackHours: 4,
      };

      const preventDefault = vi.fn();
      await modal.handleSave({ preventDefault } as any);

      expect(onSave).toHaveBeenCalledWith({
        standing: 'Senior',
        major: 'Computer Science B.S.',
        minor: 'Robotics',
        majorRequirementsTaken: [],
        preferences: {
          targetTerm: 'Spring 2027',
          targetCredits: 18,
          earliestStartTime: '08:00',
          latestEndTime: '18:00',
          preferredFreeDays: ['Tuesday', 'Thursday'],
          maxBackToBackHours: 4,
          desiredGeCount: 1,
          preferredTimeGapMinutes: null,
        },
      });

      expect(modal.state.validationError).toBeNull();
      expect(modal.state.isSaving).toBe(false);
      expect(onClose).toHaveBeenCalled();
    });

    it('converts empty string minor to null when saving', async () => {
      const onSave = vi.fn().mockResolvedValue(undefined);
      const modal = new PreferencesModal({
        isOpen: true,
        user: mockUser,
        onClose: vi.fn(),
        onSave,
      });

      modal.state = {
        ...modal.state,
        minor: '',
      };

      await modal.handleSave({ preventDefault: vi.fn() } as any);

      expect(onSave).toHaveBeenCalledWith(
        expect.objectContaining({
          minor: null,
        })
      );
    });

    it('sanitizes empty time strings to undefined before saving', async () => {
      const onSave = vi.fn().mockResolvedValue(undefined);
      const modal = new PreferencesModal({
        isOpen: true,
        user: mockUser,
        onClose: vi.fn(),
        onSave,
      });

      modal.state = {
        ...modal.state,
        earliestStartTime: '   ',
        latestEndTime: '',
      };

      await modal.handleSave({ preventDefault: vi.fn() } as any);

      expect(onSave).toHaveBeenCalledWith(
        expect.objectContaining({
          preferences: expect.objectContaining({
            earliestStartTime: undefined,
            latestEndTime: undefined,
          }),
        })
      );
    });

    it('flags validation error via shared Zod schema when targetCredits is out of range', async () => {
      const onSave = vi.fn();
      const modal = new PreferencesModal({
        isOpen: true,
        user: mockUser,
        onClose: vi.fn(),
        onSave,
      });

      modal.state = {
        ...modal.state,
        targetCredits: 30, // max is 25
      };

      await modal.handleSave({ preventDefault: vi.fn() } as any);

      expect(modal.state.validationError).toBeDefined();
      expect(onSave).not.toHaveBeenCalled();
    });

    it('displays error and halts spinner if onSave rejects', async () => {
      const onSave = vi.fn().mockRejectedValue(new Error('Network failure'));
      const onClose = vi.fn();

      const modal = new PreferencesModal({
        isOpen: true,
        user: mockUser,
        onClose,
        onSave,
      });

      await modal.handleSave({ preventDefault: vi.fn() } as any);

      expect(modal.state.validationError).toBe('Network failure');
      expect(modal.state.isSaving).toBe(false);
      expect(onClose).not.toHaveBeenCalled();
    });

    it('displays generic error message if error object lacks message', async () => {
      const onSave = vi.fn().mockRejectedValue({});
      const modal = new PreferencesModal({
        isOpen: true,
        user: mockUser,
        onClose: vi.fn(),
        onSave,
      });

      await modal.handleSave({ preventDefault: vi.fn() } as any);

      expect(modal.state.validationError).toBe(
        'Failed to update preferences. Please check your inputs.'
      );
    });
  });

  describe('HTML Rendering & Layout Sections', () => {
    it('returns null when isOpen is false', () => {
      const html = renderToString(
        React.createElement(PreferencesModal, {
          isOpen: false,
          user: mockUser,
          onClose: vi.fn(),
          onSave: vi.fn(),
        })
      );

      expect(html).toBe('');
    });

    it('renders all three sections when isOpen is true', () => {
      const html = cleanHtml(
        renderToString(
          React.createElement(PreferencesModal, {
            isOpen: true,
            user: mockUser,
            onClose: vi.fn(),
            onSave: vi.fn(),
          })
        )
      );

      // Header
      expect(html).toContain('Refine Degree &amp; Scheduling Preferences');

      // Section 1: Academic Profile
      expect(html).toContain('Section 1: Academic Profile');
      expect(html).toContain('Class Standing');
      expect(html).toContain('Declared Major');
      expect(html).toContain('Minor (Optional)');

      // Section 2: Quarter Capacity
      expect(html).toContain('Section 2: Quarter Capacity');
      expect(html).toContain('Target Quarter Term');
      expect(html).toContain('Target Unit Load');
      expect(html).toContain('15 Credits');
      expect(html).toContain('type="range"');
      expect(html).toContain('min="10"');
      expect(html).toContain('max="20"');

      // Section 3: Time & Day Constraints
      expect(html).toContain('Section 3: Time &amp; Day Constraints');
      expect(html).toContain('Earliest Class Start');
      expect(html).toContain('Latest Class End');
      expect(html).toContain('Preferred Free Days');
      expect(html).toContain('Friday');
      expect(html).toContain('Max Back-to-Back Hours');

      // Buttons
      expect(html).toContain('Cancel');
      expect(html).toContain('Save Changes');
      expect(html).toContain('Export JSON');
      expect(html).toContain('Import JSON');
    });

    it('renders validation error banner when validationError is present in state', () => {
      const modal = new PreferencesModal({
        isOpen: true,
        user: mockUser,
        onClose: vi.fn(),
        onSave: vi.fn(),
      });
      modal.state = {
        ...modal.state,
        validationError: 'Earliest start time must not be later than latest end time.',
      };

      const html = renderToString(modal.render());
      expect(html).toContain('Earliest start time must not be later than latest end time.');
      expect(html).toContain('⚠️');
    });

    it('renders loading spinner and disabled state when isSaving is true', () => {
      const modal = new PreferencesModal({
        isOpen: true,
        user: mockUser,
        onClose: vi.fn(),
        onSave: vi.fn(),
      });
      modal.state = {
        ...modal.state,
        isSaving: true,
      };

      const html = renderToString(modal.render());
      expect(html).toContain('Saving Changes...');
      expect(html).toContain('disabled=""');
      expect(html).toContain('animate-spin');
    });

    it('renders desiredGeCount slider (auto-0 locked when all GEs satisfied) and preferredTimeGapMinutes control', () => {
      const htmlDefault = cleanHtml(
        renderToString(
          React.createElement(PreferencesModal, {
            isOpen: true,
            user: {
              ...mockUser,
              geStatus: { source: 'UCSC', completed: ['CC'], remaining: ['ER', 'TA'] },
            } as any,
            onClose: vi.fn(),
            onSave: vi.fn(),
          })
        )
      );
      expect(htmlDefault).toContain('Desired GE Courses This Quarter');
      expect(htmlDefault).toContain('1 GE');
      expect(htmlDefault).toContain('Preferred Time Gap Between Classes');
      expect(htmlDefault).toContain('No Preference');

      const completedModal = new PreferencesModal({
        isOpen: true,
        user: {
          ...mockUser,
          preferences: { ...mockUser.preferences, desiredGeCount: 2 },
          geStatus: { source: 'UCSC', completed: ['CC', 'ER'], remaining: [] },
        } as any,
        onClose: vi.fn(),
        onSave: vi.fn(),
      });
      expect(completedModal.state.desiredGeCount).toBe(0);
      const htmlCompleted = cleanHtml(renderToString(completedModal.render()));
      expect(htmlCompleted).toContain('All GEs Completed');
      expect(htmlCompleted).toContain('0 GE');
    });

    it('renders and saves majorRequirementsTaken completed courses inside PreferencesModal', async () => {
      const onSave = vi.fn().mockResolvedValue(undefined);
      const modal = new PreferencesModal({
        isOpen: true,
        user: {
          ...mockUser,
          majorRequirementsTaken: ['CSE 12', 'CSE 16'],
        } as any,
        onClose: vi.fn(),
        onSave,
      });

      const html = cleanHtml(renderToString(modal.render()));
      expect(html).toContain('Completed Courses');
      expect(html).toContain('CSE 12');
      expect(html).toContain('Department Code');
      expect(html).toContain('Course Number');
      expect(html).not.toContain('CSE 20: Beginning Programming in Python');

      modal.state = {
        ...modal.state,
        majorRequirementsTaken: ['CSE 12', 'CSE 16', 'CSE 20'],
      };
      await modal.handleSave({ preventDefault: vi.fn() } as any);

      expect(onSave).toHaveBeenCalledWith(
        expect.objectContaining({
          majorRequirementsTaken: ['CSE 12', 'CSE 16', 'CSE 20'],
        })
      );
    });

    it('renders cascading catalog dropdowns and enforces mandatory Step 2 on OnboardingPage', async () => {
      const { OnboardingPageComponent } = await import('../src/pages/OnboardingPage');
      const { CompletedCoursesSelector } = await import(
        '../src/components/common/CompletedCoursesSelector'
      );

      const selectorHtml = cleanHtml(
        renderToString(
          React.createElement(CompletedCoursesSelector, {
            selectedCourses: ['CSE 12'],
            onChange: vi.fn(),
            catalogDirectory: {
              departments: ['AM', 'CSE'],
              coursesByDepartment: {
                AM: [{ code: 'AM 10', number: '10', title: 'Math Methods I' }],
                CSE: [
                  { code: 'CSE 20', number: '20', title: 'Beginning Programming in Python' },
                  { code: 'CSE 40', number: '40', title: 'Machine Learning Basics' },
                ],
              },
            },
          })
        )
      );
      expect(selectorHtml).toContain('Department Code');
      expect(selectorHtml).toContain('Course Number');
      expect(selectorHtml).toContain('20 — Beginning Programming in Python');
      expect(selectorHtml).toContain('40 — Machine Learning Basics');
      expect(selectorHtml).toContain('Remove CSE 12');

      const page = new OnboardingPageComponent({
        navigate: vi.fn(),
        location: { pathname: '/onboarding' } as any,
        params: {} as any,
      });
      page.state = {
        ...page.state,
        isLoading: false,
        currentStep: 2,
      };
      const step2Html = cleanHtml(renderToString(page.render()));
      expect(step2Html).not.toContain('Skip this step');
      expect(step2Html).toContain('*Required');
      expect(step2Html).toContain('Department Code');
      expect(step2Html).toContain('Course Number');

      // Blocks advancing with 0 courses unless confirmation checkbox is checked
      await page.handleNext();
      expect(page.state.currentStep).toBe(2);
      expect(page.state.stepValidationError).toContain('Completed courses are required');
    });

    it('renders removable chips for Pinned Courses (lockedCourses) and Never Take Courses (excludedCourses) while silently preserving sessionExcludedCourses on Save', async () => {
      const onSave = vi.fn().mockResolvedValue(undefined);
      const modal = new PreferencesModal({
        isOpen: true,
        user: {
          ...mockUser,
          preferences: {
            ...mockUser.preferences,
            lockedCourses: ['CSE 30', 'CSE 100'],
            excludedCourses: ['AM 10'],
            sessionExcludedCourses: ['EART 10'],
          },
        } as any,
        onClose: vi.fn(),
        onSave,
      });

      const html = cleanHtml(renderToString(modal.render()));
      expect(html).toContain('Pinned Courses');
      expect(html).toContain('Never Take Courses');
      expect(html).toContain('Remove pinned course CSE 30');
      expect(html).toContain('Remove pinned course CSE 100');
      expect(html).toContain('Remove excluded course AM 10');
      expect(html).not.toContain('EART 10');

      modal.handleRemoveLockedCourse('CSE 30');
      modal.handleRemoveLockedCourse('CSE 100');
      modal.handleRemoveExcludedCourse('AM 10');

      await modal.handleSave({ preventDefault: vi.fn() } as any);
      expect(onSave).toHaveBeenCalledWith(
        expect.objectContaining({
          preferences: expect.objectContaining({
            lockedCourses: [],
            excludedCourses: [],
            sessionExcludedCourses: ['EART 10'],
          }),
        })
      );
    });
  });
});
