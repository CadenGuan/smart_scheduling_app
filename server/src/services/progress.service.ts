import { progressQueries } from '../db/queries/progressQueries.js';
import { userQueries } from '../db/queries/userQueries.js';
import { OnboardingProgressPayload, computeRemainingGEs } from 'shared';

export class ProgressService {
  static getProgress(userId: string) {
    const row = progressQueries.getProgress(userId);
    if (!row) {
      return {
        userId,
        completed: false,
        lastStep: 1,
        skippedSteps: [],
        draftAnswers: {},
      };
    }

    return {
      userId: row.user_id,
      completed: row.completed === 1,
      lastStep: row.last_step,
      skippedSteps: JSON.parse(row.skipped_steps || '[]'),
      draftAnswers: JSON.parse(row.draft_answers || '{}'),
      updatedAt: row.updated_at,
    };
  }

  static saveProgress(userId: string, payload: OnboardingProgressPayload) {
    progressQueries.upsertProgress({
      user_id: userId,
      completed: payload.completed ? 1 : 0,
      last_step: payload.lastStep,
      skipped_steps: JSON.stringify(payload.skippedSteps || []),
      draft_answers: JSON.stringify(payload.draftAnswers || {}),
    });

    // If profile fields are present in draft answers, sync them to users table
    const answers = payload.draftAnswers;
    if (answers) {
      const hasGeUpdate = Boolean(answers.geSource || answers.geCategoriesCompleted);
      const remainingGes = hasGeUpdate
        ? computeRemainingGEs(answers.geCategoriesCompleted ?? [])
        : null;

      let updatedPreferencesStr: string | undefined;
      if (remainingGes && remainingGes.length === 0) {
        const existingUser = userQueries.findUserById(userId);
        let parsedPrefs: Record<string, any> = {};
        if (existingUser?.preferences) {
          try {
            parsedPrefs = JSON.parse(existingUser.preferences);
          } catch {
            parsedPrefs = {};
          }
        }
        updatedPreferencesStr = JSON.stringify({ ...parsedPrefs, desiredGeCount: 0 });
      }

      userQueries.updateUserProfile(userId, {
        standing: answers.standing,
        major: answers.major,
        minor: answers.minor,
        intended_major: answers.intendedMajor,
        ge_status: hasGeUpdate
          ? JSON.stringify({
              source: answers.geSource ?? 'UCSC',
              completed: answers.geCategoriesCompleted ?? [],
              remaining: remainingGes,
            })
          : undefined,
        preferences: updatedPreferencesStr,
        major_requirements_taken: answers.majorRequirementsTaken
          ? JSON.stringify(answers.majorRequirementsTaken)
          : undefined,
        breaks_preference: answers.scheduledBreaks
          ? JSON.stringify(answers.scheduledBreaks)
          : undefined,
      });
    }

    return this.getProgress(userId);
  }
}
