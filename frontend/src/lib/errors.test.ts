import { describe, expect, it } from "vitest";
import { ApiError } from "@/api/client";
import { couldNot, errorMessage } from "./errors";

describe("errorMessage", () => {
  // These are the backend's real details: lowercase fragments, not sentences for the screen.
  it.each([
    [413, "the file is larger than 10 MB", "Could not upload file. The file is larger than 10 MB."],
    [
      409,
      "none of this tier's assets can be drafted yet",
      "Could not upload file. None of this tier's assets can be drafted yet.",
    ],
    [404, "no such source", "Could not upload file. No such source."],
    [422, "The tier is not set.", "Could not upload file. The tier is not set."],
  ])("turns the %s detail %j into a reason", (status, detail, message) => {
    expect(errorMessage(new ApiError(status, { detail }), "upload file")).toBe(message);
  });

  it.each([
    ["a validation list", new ApiError(422, { detail: [{ type: "missing" }] })],
    ["an empty detail", new ApiError(409, { detail: "  " })],
    ["a server error, whatever it says", new ApiError(500, { detail: "database is locked" })],
    ["no body", new ApiError(404, undefined)],
    ["a text body", new ApiError(502, "Bad gateway")],
    ["a network failure", new TypeError("Failed to fetch")],
  ])("gives no reason for %s", (_, error) => {
    expect(errorMessage(error, "add note")).toBe("Could not add note. Try again.");
  });
});

describe("couldNot", () => {
  it("adds one full stop and a capital, and keeps an existing full stop", () => {
    expect(couldNot("write the draft", "the model call failed: refusal")).toBe(
      "Could not write the draft. The model call failed: refusal.",
    );
    expect(couldNot("write the draft", "Worker restarted.")).toBe(
      "Could not write the draft. Worker restarted.",
    );
  });

  it("falls back to Try again when there is no reason", () => {
    expect(couldNot("write the draft", null)).toBe("Could not write the draft. Try again.");
  });
});
