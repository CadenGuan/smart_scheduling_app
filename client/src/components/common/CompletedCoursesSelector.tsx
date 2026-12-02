import React, { useEffect, useState } from 'react';
import { CalendarService } from '../../services/calendarService';

export interface CatalogCourseOption {
  code: string;
  number: string;
  title: string;
}

export interface CatalogLectureDirectory {
  departments: string[];
  coursesByDepartment: Record<string, CatalogCourseOption[]>;
}

let cachedCatalogDirectory: CatalogLectureDirectory | null = null;

interface CompletedCoursesSelectorProps {
  selectedCourses: string[];
  onChange: (updated: string[]) => void;
  showZeroCoursesConfirmation?: boolean;
  zeroCoursesConfirmed?: boolean;
  onZeroCoursesConfirmedChange?: (checked: boolean) => void;
  catalogDirectory?: CatalogLectureDirectory;
}

function getInitialDepartment(departments: string[]): string {
  if (departments.includes('CSE')) return 'CSE';
  return departments[0] || '';
}

/**
 * Cascading (Department, Course Number) dropdown selector backed by academic_catalog.db LECTURE rows.
 */
export const CompletedCoursesSelector: React.FC<CompletedCoursesSelectorProps> = ({
  selectedCourses,
  onChange,
  showZeroCoursesConfirmation = false,
  zeroCoursesConfirmed = false,
  onZeroCoursesConfirmedChange,
  catalogDirectory,
}) => {
  const initialDir = catalogDirectory || cachedCatalogDirectory;
  const [directory, setDirectory] = useState<CatalogLectureDirectory>(
    initialDir || { departments: [], coursesByDepartment: {} }
  );
  const [isLoading, setIsLoading] = useState<boolean>(!initialDir);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [selectedDept, setSelectedDept] = useState<string>(
    initialDir ? getInitialDepartment(initialDir.departments) : ''
  );
  const [selectedCode, setSelectedCode] = useState<string>(() => {
    if (!initialDir) return '';
    const dept = getInitialDepartment(initialDir.departments);
    return initialDir.coursesByDepartment[dept]?.[0]?.code || '';
  });

  useEffect(() => {
    if (catalogDirectory) {
      setDirectory(catalogDirectory);
      const dept = getInitialDepartment(catalogDirectory.departments);
      setSelectedDept((prev) =>
        prev && catalogDirectory.departments.includes(prev) ? prev : dept
      );
      setSelectedCode(
        (prev) =>
          prev ||
          catalogDirectory.coursesByDepartment[
            selectedDept && catalogDirectory.departments.includes(selectedDept)
              ? selectedDept
              : dept
          ]?.[0]?.code ||
          ''
      );
      setIsLoading(false);
      return;
    }

    if (cachedCatalogDirectory) {
      setDirectory(cachedCatalogDirectory);
      const dept = getInitialDepartment(cachedCatalogDirectory.departments);
      setSelectedDept(dept);
      setSelectedCode(cachedCatalogDirectory.coursesByDepartment[dept]?.[0]?.code || '');
      setIsLoading(false);
      return;
    }

    let cancelled = false;
    setIsLoading(true);
    CalendarService.getCatalogCourses()
      .then((data) => {
        if (cancelled) return;
        cachedCatalogDirectory = data;
        setDirectory(data);
        const dept = getInitialDepartment(data.departments);
        setSelectedDept(dept);
        setSelectedCode(data.coursesByDepartment[dept]?.[0]?.code || '');
        setLoadError(null);
      })
      .catch(() => {
        if (!cancelled) {
          setLoadError('Unable to load course catalog.');
        }
      })
      .finally(() => {
        if (!cancelled) {
          setIsLoading(false);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [catalogDirectory]);

  const normalizedSet = new Set(
    selectedCourses.map((c) => c.trim().toUpperCase()).filter(Boolean)
  );
  const deptCourses = directory.coursesByDepartment[selectedDept] || [];

  const handleDepartmentChange = (dept: string): void => {
    setSelectedDept(dept);
    const nextCourses = directory.coursesByDepartment[dept] || [];
    const firstUnselected = nextCourses.find((c) => !normalizedSet.has(c.code));
    setSelectedCode(firstUnselected?.code || nextCourses[0]?.code || '');
  };

  const handleAddSelected = (): void => {
    const codeToAdd = selectedCode.trim().toUpperCase();
    if (!codeToAdd) return;
    if (!normalizedSet.has(codeToAdd)) {
      onChange([...selectedCourses, codeToAdd]);
      if (zeroCoursesConfirmed && onZeroCoursesConfirmedChange) {
        onZeroCoursesConfirmedChange(false);
      }
    }
  };

  const handleRemove = (code: string): void => {
    const norm = code.trim().toUpperCase();
    onChange(selectedCourses.filter((c) => c.trim().toUpperCase() !== norm));
  };

  return (
    <div className="space-y-3">
      {/* Cascading Department + Course Number Dropdowns */}
      <div className="grid grid-cols-1 sm:grid-cols-12 gap-2 items-end">
        <div className="sm:col-span-4">
          <label
            htmlFor="completed-dept-select"
            className="block text-[11px] font-semibold text-slate-600 uppercase mb-1"
          >
            Department Code
          </label>
          <select
            id="completed-dept-select"
            aria-label="Department code"
            value={selectedDept}
            disabled={isLoading || directory.departments.length === 0}
            onChange={(e) => handleDepartmentChange(e.target.value)}
            className="w-full px-3 py-2 bg-slate-50 border border-slate-300 rounded-xl text-sm focus:ring-2 focus:ring-[#00B4DB] focus:outline-none disabled:opacity-60"
          >
            {directory.departments.length === 0 ? (
              <option value="">{isLoading ? 'Loading...' : 'No departments'}</option>
            ) : (
              directory.departments.map((dept) => (
                <option key={dept} value={dept}>
                  {dept}
                </option>
              ))
            )}
          </select>
        </div>

        <div className="sm:col-span-6">
          <label
            htmlFor="completed-course-select"
            className="block text-[11px] font-semibold text-slate-600 uppercase mb-1"
          >
            Course Number
          </label>
          <select
            id="completed-course-select"
            aria-label="Course number"
            value={selectedCode}
            disabled={isLoading || deptCourses.length === 0}
            onChange={(e) => setSelectedCode(e.target.value)}
            className="w-full px-3 py-2 bg-slate-50 border border-slate-300 rounded-xl text-sm focus:ring-2 focus:ring-[#00B4DB] focus:outline-none disabled:opacity-60"
          >
            {deptCourses.length === 0 ? (
              <option value="">{isLoading ? 'Loading courses...' : 'Select department'}</option>
            ) : (
              deptCourses.map((course) => (
                <option key={course.code} value={course.code}>
                  {course.number}
                  {course.title ? ` — ${course.title}` : ''}
                </option>
              ))
            )}
          </select>
        </div>

        <div className="sm:col-span-2">
          <button
            type="button"
            onClick={handleAddSelected}
            disabled={isLoading || !selectedCode || normalizedSet.has(selectedCode)}
            className="w-full px-3 py-2 bg-[#00B4DB] hover:bg-[#0098ba] disabled:bg-slate-200 disabled:text-slate-400 text-white text-xs font-bold rounded-xl transition-colors"
          >
            + Add
          </button>
        </div>
      </div>

      {loadError && <p className="text-xs text-rose-600 font-medium">{loadError}</p>}

      {/* Selected completed courses list (removable) */}
      {selectedCourses.length > 0 ? (
        <div className="flex flex-wrap gap-1.5 p-2.5 bg-slate-50 border border-slate-200 rounded-xl">
          {selectedCourses.map((course) => {
            const norm = course.trim().toUpperCase();
            return (
              <span
                key={norm}
                className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-[#E0F7FA] text-[#008ba8] border border-[#00B4DB]/30 text-xs font-bold"
              >
                <span>{norm}</span>
                <button
                  type="button"
                  aria-label={`Remove ${norm}`}
                  onClick={() => handleRemove(norm)}
                  className="text-[#008ba8] hover:text-rose-600 font-bold leading-none"
                >
                  ×
                </button>
              </span>
            );
          })}
        </div>
      ) : (
        <p className="text-xs text-slate-400 italic">No completed courses selected yet.</p>
      )}

      {showZeroCoursesConfirmation && (
        <label className="flex items-center gap-2 text-xs text-slate-700 font-medium pt-1 cursor-pointer">
          <input
            type="checkbox"
            checked={zeroCoursesConfirmed}
            onChange={(e) => onZeroCoursesConfirmedChange?.(e.target.checked)}
            className="rounded border-slate-300 text-[#00B4DB] focus:ring-[#00B4DB]"
          />
          <span>I have completed 0 college courses so far (Freshman / None yet)</span>
        </label>
      )}
    </div>
  );
};
