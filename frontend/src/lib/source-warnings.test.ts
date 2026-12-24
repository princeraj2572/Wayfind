import type { AskResponse } from "./types";
import { sourceWarnings } from "./source-warnings";

const NOW = new Date("2026-12-24T12:00:00Z");
const source = (n: number, updated_at: string) => ({ n, chunk_id: n, document_id: n, title: `D${n}`, text: "", updated_at });
const data = (over: Partial<AskResponse>): AskResponse => ({
  answer: "A [1] and B [2].",
  answer_error: null,
  sources: [source(1, "2026-10-01T00:00:00Z"), source(2, "2026-12-01T00:00:00Z")],
  conflicts: [],
  ...over,
});

test("recent sources that agree need no warning", () => {
  expect(sourceWarnings(data({}), NOW)).toEqual([]);
});

test("disagreeing sources are named, with the most recently updated one", () => {
  expect(sourceWarnings(data({ conflicts: [1, 2] }), NOW)).toEqual([
    "Sources 1 and 2 disagree. Source 2 was updated most recently. Check them before you rely on this answer.",
  ]);
});

test("no source is called the newest when they were updated on the same day", () => {
  const sources = [source(1, "2026-12-01T08:00:00Z"), source(2, "2026-12-01T09:00:00Z")];
  expect(sourceWarnings(data({ conflicts: [1, 2], sources }), NOW)).toEqual([
    "Sources 1 and 2 disagree. Check them before you rely on this answer.",
  ]);
});

test("a cited source not updated for over a year may be out of date", () => {
  const sources = [source(1, "2024-11-01T00:00:00Z"), source(2, "2026-12-01T00:00:00Z")];
  expect(sourceWarnings(data({ sources }), NOW)).toEqual(["Source 1 was last updated over a year ago and may be out of date."]);
});

test("several old sources share one warning", () => {
  const sources = [source(1, "2024-11-01T00:00:00Z"), source(2, "2023-12-01T00:00:00Z")];
  expect(sourceWarnings(data({ sources }), NOW)).toEqual([
    "Sources 1 and 2 were last updated over a year ago and may be out of date.",
  ]);
});

test("an old source the answer does not cite gives no warning", () => {
  const sources = [source(1, "2026-10-01T00:00:00Z"), source(2, "2020-01-01T00:00:00Z")];
  expect(sourceWarnings(data({ answer: "A [1].", sources }), NOW)).toEqual([]);
});
