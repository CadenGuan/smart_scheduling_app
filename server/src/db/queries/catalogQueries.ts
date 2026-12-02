import { createRequire } from 'module';
import fs from 'fs';
import { config } from '../../config.js';

const require = createRequire(import.meta.url);
const { DatabaseSync } = require('node:sqlite');

export interface CatalogCourseOption {
  code: string;
  number: string;
  title: string;
}

export interface CatalogLectureDirectory {
  departments: string[];
  coursesByDepartment: Record<string, CatalogCourseOption[]>;
}

let cachedPath = '';
let cachedMtimeMs = -1;
let cachedDirectory: CatalogLectureDirectory | null = null;

function compareCourseNumbers(a: string, b: string): number {
  const ma = /^(\d+)([A-Z]*)$/i.exec(a.trim());
  const mb = /^(\d+)([A-Z]*)$/i.exec(b.trim());
  if (ma && mb) {
    const numDiff = parseInt(ma[1], 10) - parseInt(mb[1], 10);
    if (numDiff !== 0) return numDiff;
    return ma[2].localeCompare(mb[2]);
  }
  return a.localeCompare(b);
}

/**
 * Queries distinct LECTURE courses from academic_catalog.db grouped by department code
 * and sorted naturally by course number.
 */
export const catalogQueries = {
  getLectureCoursesByDepartment(dbPath: string = config.CATALOG_DB_PATH): CatalogLectureDirectory {
    if (!dbPath || !fs.existsSync(dbPath)) {
      return { departments: [], coursesByDepartment: {} };
    }

    const stat = fs.statSync(dbPath);
    if (cachedDirectory && cachedPath === dbPath && cachedMtimeMs === stat.mtimeMs) {
      return cachedDirectory;
    }

    const catalogDb = new DatabaseSync(dbPath, { readOnly: true });
    try {
      const rows = catalogDb
        .prepare(
          `
          SELECT course_code, title
          FROM courses
          WHERE section_type = 'LECTURE'
            AND course_code IS NOT NULL
          GROUP BY course_code
          ORDER BY course_code ASC
        `
        )
        .all() as Array<{ course_code: string; title?: string }>;

      const grouped: Record<string, CatalogCourseOption[]> = {};
      for (const row of rows) {
        const cleanCode = String(row.course_code || '')
          .trim()
          .toUpperCase();
        const parts = cleanCode.split(/\s+/);
        if (parts.length < 2) continue;

        const dept = parts[0];
        const number = parts.slice(1).join(' ');
        const rawTitle = String(row.title || '').trim();
        const title = rawTitle.startsWith(cleanCode)
          ? rawTitle.slice(cleanCode.length).replace(/^[:\s-]+/, '')
          : rawTitle;

        if (!grouped[dept]) {
          grouped[dept] = [];
        }
        grouped[dept].push({
          code: cleanCode,
          number,
          title,
        });
      }

      const departments = Object.keys(grouped).sort((a, b) => a.localeCompare(b));
      for (const dept of departments) {
        grouped[dept].sort((a, b) => compareCourseNumbers(a.number, b.number));
      }

      const result: CatalogLectureDirectory = {
        departments,
        coursesByDepartment: grouped,
      };
      cachedPath = dbPath;
      cachedMtimeMs = stat.mtimeMs;
      cachedDirectory = result;
      return result;
    } finally {
      catalogDb.close();
    }
  },

  getCourseCreditsMap(dbPath: string = config.CATALOG_DB_PATH): Record<string, number> {
    if (!dbPath || !fs.existsSync(dbPath)) {
      return {};
    }
    const catalogDb = new DatabaseSync(dbPath, { readOnly: true });
    try {
      const rows = catalogDb
        .prepare(
          `
          SELECT course_code, MAX(COALESCE(credits, 5)) AS credits
          FROM courses
          WHERE section_type = 'LECTURE'
            AND course_code IS NOT NULL
          GROUP BY course_code
        `
        )
        .all() as Array<{ course_code: string; credits: number }>;
      const map: Record<string, number> = {};
      for (const r of rows) {
        const key = String(r.course_code || '')
          .trim()
          .toUpperCase();
        if (key) {
          map[key] = Number(r.credits ?? 5);
        }
      }
      return map;
    } finally {
      catalogDb.close();
    }
  },
};
