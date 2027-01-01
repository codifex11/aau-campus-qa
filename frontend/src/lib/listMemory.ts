/** Remembers the question list so that going back lands where the reader was. */
export interface ListSnapshot {
  query: string;
  course: string;
  tag: string;
  status: string;
  pages: number;
  searchLimit: number;
  scrollY: number;
}

let snapshot: ListSnapshot | null = null;
let returning = false;

if (typeof window !== "undefined") {
  window.addEventListener("popstate", () => {
    returning = true;
  });
}

export const saveList = (value: ListSnapshot) => {
  snapshot = value;
  returning = false;
};
export const markReturning = () => {
  returning = true;
};
export const restoreList = () => (returning ? snapshot : null);
export const clearReturning = () => {
  returning = false;
};
