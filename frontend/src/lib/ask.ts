import { ApiError, apiResponse, jsonBody } from "./api";
import type { AskResponse, AskSource } from "./types";

type AskEvent =
  | { type: "sources"; sources: AskSource[] }
  | { type: "text"; text: string }
  | ({ type: "done" } & AskResponse);

/** Ask a question; `onProgress` gets the sources and the text so far, the promise resolves to the final answer. */
export async function streamAsk(
  body: { question: string; previous_questions: string[]; space_ids?: number[] },
  onProgress: (sources: AskSource[], text: string) => void,
): Promise<AskResponse> {
  const res = await apiResponse("/ask/stream", { method: "POST", body: jsonBody(body) });
  const reader = res.body?.getReader();
  const decoder = new TextDecoder();
  let sources: AskSource[] = [];
  let text = "";
  let buffer = "";
  try {
    while (reader) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split("\n");
      buffer = lines.pop() ?? ""; // the last piece may be half a line
      for (const line of lines) {
        const event = JSON.parse(line) as AskEvent;
        if (event.type === "done") return event;
        if (event.type === "sources") sources = event.sources;
        else text += event.text;
        onProgress(sources, text);
      }
    }
  } catch {
    /* connection lost: reported below */
  }
  throw new ApiError(0, "The answer was interrupted. Try again.");
}
