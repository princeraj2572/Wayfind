import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { makeSpace } from "@/test/fixtures";
import { renderWithClient } from "@/test/render";
import type { AskResponse } from "@/lib/types";
import { server, setupMockServer } from "@/test/server";
import { AskView } from "./ask-view";

setupMockServer();

const SPACES = [makeSpace(), makeSpace({ id: 2, name: "Engineering", role: "viewer" })];
const TODAY = new Date().toISOString();
const SOURCES = [
  { n: 1, chunk_id: 11, document_id: 5, title: "Refund Policy", text: "# Refund Policy\nRefunds within 30 days.", updated_at: TODAY },
  { n: 2, chunk_id: 12, document_id: 6, title: "Enterprise SLA", text: "Enterprise customers get 60 days.", updated_at: TODAY },
];

function mockSpaces(spaces = SPACES) {
  server.use(http.get("*/api/spaces", () => HttpResponse.json(spaces)));
}

const line = (type: string, data: object) => JSON.stringify({ type, ...data }) + "\n";

/** A finished streamed answer, as the API sends it. */
function reply(answer: Omit<AskResponse, "conflicts"> & { conflicts?: number[] }) {
  const data = { conflicts: [], ...answer };
  return new HttpResponse(
    line("sources", { sources: data.sources }) + (data.answer ? line("text", { text: data.answer }) : "") + line("done", data),
  );
}

/** A streamed answer the test sends line by line. */
function openReply() {
  const encoder = new TextEncoder();
  let controller!: ReadableStreamDefaultController<Uint8Array>;
  const body = new ReadableStream<Uint8Array>({ start: (c) => void (controller = c) });
  return {
    response: new HttpResponse(body),
    send: (text: string) => controller.enqueue(encoder.encode(text)),
    close: () => controller.close(),
  };
}

async function ask(text: string) {
  await userEvent.type(await screen.findByLabelText("Your question"), text);
  await userEvent.click(screen.getByRole("button", { name: "Ask" }));
}

test("shows an answer with citation chips and source cards", async () => {
  mockSpaces();
  server.use(
    http.post("*/api/ask/stream", () =>
      reply({ answer: "Enterprise gets 60 days [2].", answer_error: null, sources: SOURCES }),
    ),
  );
  renderWithClient(<AskView initialSpaceId={null} />);
  await ask("refund policy?");
  expect(await screen.findByText(/Enterprise gets 60 days/)).toBeInTheDocument();
  expect(screen.getByText("refund policy?")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Show source 2" })).toBeInTheDocument();
  expect(screen.getByRole("link", { name: /Refund Policy/ })).toHaveAttribute("href", "/d/5");
  expect(screen.getByRole("link", { name: /Enterprise SLA/ })).toHaveAttribute("href", "/d/6");
});

test("clicking a chip highlights its source", async () => {
  mockSpaces();
  server.use(
    http.post("*/api/ask/stream", () =>
      reply({ answer: "Answer [1] and [2].", answer_error: null, sources: SOURCES }),
    ),
  );
  renderWithClient(<AskView initialSpaceId={null} />);
  await ask("q");
  await userEvent.click(await screen.findByRole("button", { name: "Show source 2" }));
  expect(screen.getByRole("link", { name: /Enterprise SLA/ })).toHaveAttribute("aria-current", "true");
  expect(screen.getByRole("link", { name: /Refund Policy/ })).not.toHaveAttribute("aria-current");
});

test("chips only render for real sources", async () => {
  mockSpaces();
  server.use(
    http.post("*/api/ask/stream", () =>
      reply({ answer: "See [1] and [9].", answer_error: null, sources: [SOURCES[0]] }),
    ),
  );
  renderWithClient(<AskView initialSpaceId={null} />);
  await ask("q");
  expect(await screen.findByRole("button", { name: "Show source 1" })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Show source 9" })).not.toBeInTheDocument();
  expect(screen.getByText(/\[9\]/)).toBeInTheDocument();
});

test("when the answer service is down the sources still show with a notice", async () => {
  mockSpaces();
  server.use(
    http.post("*/api/ask/stream", () =>
      reply({ answer: null, answer_error: "ANTHROPIC_API_KEY is not set", sources: SOURCES }),
    ),
  );
  renderWithClient(<AskView initialSpaceId={null} />);
  await ask("q");
  expect(await screen.findByText(/answer service is unavailable/i)).toBeInTheDocument();
  expect(screen.queryByText(/ANTHROPIC_API_KEY/)).not.toBeInTheDocument();
  expect(screen.getByRole("link", { name: /Refund Policy/ })).toBeInTheDocument();
});

test("no matches shows a plain message", async () => {
  mockSpaces();
  server.use(
    http.post("*/api/ask/stream", () =>
      reply({ answer: null, answer_error: "no matching documents found", sources: [] }),
    ),
  );
  renderWithClient(<AskView initialSpaceId={null} />);
  await ask("q");
  expect(await screen.findByText(/no matching documents were found/i)).toBeInTheDocument();
});

test("sends no space filter for All spaces and one id when a space is chosen", async () => {
  mockSpaces();
  const bodies: unknown[] = [];
  server.use(
    http.post("*/api/ask/stream", async ({ request }) => {
      bodies.push(await request.json());
      return reply({ answer: "ok", answer_error: null, sources: [] });
    }),
  );
  renderWithClient(<AskView initialSpaceId={null} />);
  await ask("first");
  await waitFor(() => expect(bodies).toHaveLength(1));
  await userEvent.selectOptions(screen.getByLabelText("Search in"), "2");
  await ask("second");
  await waitFor(() => expect(bodies).toHaveLength(2));
  expect(bodies[0]).toEqual({ question: "first", previous_questions: [] });
  expect(bodies[1]).toEqual({ question: "second", previous_questions: ["first"], space_ids: [2] });
});

test("the space from the URL is preselected", async () => {
  mockSpaces();
  renderWithClient(<AskView initialSpaceId={2} />);
  await waitFor(() => expect(screen.getByLabelText("Search in")).toHaveValue("2"));
});

test("Enter sends and Shift+Enter adds a line", async () => {
  mockSpaces();
  let count = 0;
  server.use(
    http.post("*/api/ask/stream", () => {
      count += 1;
      return reply({ answer: "ok", answer_error: null, sources: [] });
    }),
  );
  renderWithClient(<AskView initialSpaceId={null} />);
  const box = await screen.findByLabelText("Your question");
  await userEvent.type(box, "line one{Shift>}{Enter}{/Shift}line two");
  expect(box).toHaveValue("line one\nline two");
  expect(count).toBe(0);
  await userEvent.type(box, "{Enter}");
  await waitFor(() => expect(count).toBe(1));
  expect(box).toHaveValue("");
});

test("an empty question cannot be sent", async () => {
  mockSpaces();
  renderWithClient(<AskView initialSpaceId={null} />);
  await screen.findByLabelText("Your question");
  expect(screen.getByRole("button", { name: "Ask" })).toBeDisabled();
  await userEvent.type(screen.getByLabelText("Your question"), "   ");
  expect(screen.getByRole("button", { name: "Ask" })).toBeDisabled();
});

test("an API error is shown on that answer", async () => {
  mockSpaces();
  server.use(http.post("*/api/ask/stream", () => HttpResponse.json({ detail: "boom" }, { status: 500 })));
  renderWithClient(<AskView initialSpaceId={null} />);
  await ask("q");
  expect(await screen.findByRole("alert")).toHaveTextContent("boom");
});

test("a user with no spaces is told what to do", async () => {
  mockSpaces([]);
  renderWithClient(<AskView initialSpaceId={null} />);
  expect(await screen.findByText(/not in any space yet/i)).toBeInTheDocument();
  expect(screen.getByLabelText("Your question")).toBeDisabled();
});

test("the question box is capped at 2000 characters", async () => {
  mockSpaces();
  renderWithClient(<AskView initialSpaceId={null} />);
  expect(await screen.findByLabelText("Your question")).toHaveAttribute("maxlength", "2000");
});

test("sends the last two questions, newest first, so follow-ups make sense", async () => {
  mockSpaces();
  const sent: unknown[] = [];
  server.use(
    http.post("*/api/ask/stream", async ({ request }) => {
      sent.push(((await request.json()) as { previous_questions: unknown }).previous_questions);
      return reply({ answer: `Reply ${sent.length}`, answer_error: null, sources: [] });
    }),
  );
  renderWithClient(<AskView initialSpaceId={null} />);
  for (const [i, text] of ["one", "two", "three", "four"].entries()) {
    await ask(text);
    await screen.findByText(`Reply ${i + 1}`);
  }
  expect(sent).toEqual([[], ["one"], ["two", "one"], ["three", "two"]]);
});

test("the answer appears while it is still being written", async () => {
  mockSpaces();
  const api = openReply();
  server.use(http.post("*/api/ask/stream", () => api.response));
  renderWithClient(<AskView initialSpaceId={null} />);
  await ask("q");
  api.send(line("sources", { sources: SOURCES }));
  expect(await screen.findByRole("link", { name: /Refund Policy/ })).toBeInTheDocument();
  api.send(line("text", { text: "Within 30 days [1" }));
  expect(await screen.findByText("Within 30 days")).toBeInTheDocument(); // the unfinished "[1" stays hidden
  expect(screen.getByRole("region", { name: "Answer" })).toHaveAttribute("aria-busy", "true");
  expect(screen.getByRole("button", { name: "Ask" })).toBeDisabled();
  const rest = line("text", { text: "]." });
  api.send(rest.slice(0, 9)); // a line can arrive in two parts
  api.send(rest.slice(9) + line("done", { answer: "Within 30 days [1].", answer_error: null, sources: SOURCES, conflicts: [] }));
  api.close();
  expect(await screen.findByRole("button", { name: "Show source 1" })).toBeInTheDocument();
  await waitFor(() => expect(screen.getByRole("region", { name: "Answer" })).not.toHaveAttribute("aria-busy", "true"));
});

test("text from an answer that failed part way is removed", async () => {
  mockSpaces();
  const api = openReply();
  server.use(http.post("*/api/ask/stream", () => api.response));
  renderWithClient(<AskView initialSpaceId={null} />);
  await ask("q");
  api.send(line("sources", { sources: SOURCES }) + line("text", { text: "Refunds are" }));
  expect(await screen.findByText("Refunds are")).toBeInTheDocument();
  api.send(line("done", { answer: null, answer_error: "no complete answer: max_tokens", sources: SOURCES, conflicts: [] }));
  api.close();
  expect(await screen.findByText(/answer service is unavailable/i)).toBeInTheDocument();
  expect(screen.queryByText("Refunds are")).not.toBeInTheDocument();
});

test("a connection lost part way is reported", async () => {
  mockSpaces();
  const api = openReply();
  server.use(http.post("*/api/ask/stream", () => api.response));
  renderWithClient(<AskView initialSpaceId={null} />);
  await ask("q");
  api.send(line("sources", { sources: SOURCES }) + line("text", { text: "Refunds are" }));
  expect(await screen.findByText("Refunds are")).toBeInTheDocument();
  api.close();
  expect(await screen.findByRole("alert")).toHaveTextContent("The answer was interrupted. Try again.");
});

test("warns when sources disagree and when a cited source is old", async () => {
  mockSpaces();
  const sources = [{ ...SOURCES[0], updated_at: "2020-01-02T00:00:00Z" }, SOURCES[1]];
  server.use(
    http.post("*/api/ask/stream", () => reply({ answer: "30 [1] or 60 [2].", answer_error: null, sources, conflicts: [1, 2] })),
  );
  renderWithClient(<AskView initialSpaceId={null} />);
  await ask("q");
  expect(await screen.findByText(/Sources 1 and 2 disagree. Source 2 was updated most recently/)).toBeInTheDocument();
  expect(screen.getByText(/Source 1 was last updated over a year ago/)).toBeInTheDocument();
  expect(screen.getByRole("link", { name: /Refund Policy.*Updated \d+ years ago/ })).toBeInTheDocument();
});

test("the conflict line is never shown while the answer is written", async () => {
  mockSpaces();
  const api = openReply();
  server.use(http.post("*/api/ask/stream", () => api.response));
  renderWithClient(<AskView initialSpaceId={null} />);
  await ask("q");
  for (const text of ["They differ.\n\n[confl", "ict: 1, 2", "]\n"]) {
    api.send(line("sources", { sources: SOURCES }) + line("text", { text }));
    expect(await screen.findByText("They differ.")).toBeInTheDocument();
    expect(screen.queryByText(/confl/)).not.toBeInTheDocument();
  }
  api.close();
  await screen.findByRole("alert");
});
