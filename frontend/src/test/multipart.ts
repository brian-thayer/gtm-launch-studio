/**
 * A test that uploads a file needs Node's own `FormData` and `File`. jsdom's versions are not understood by
 * Node's `fetch`: the body is sent as the text "[object FormData]" and the request fails with a content-length
 * mismatch (only when the answer is slow, which makes such a test flaky). A browser has no such problem.
 *
 * Call `useNodeFormData()` in `beforeEach` and `vi.unstubAllGlobals()` in `afterEach`, and build the file
 * with `nodeFile`.
 */
import { File as NodeFile } from "node:buffer";
import { vi } from "vitest";

/** Node's `FormData` class, reached by parsing a tiny multipart body (it isn't exported by name). */
export async function useNodeFormData() {
  const body = '--b\r\nContent-Disposition: form-data; name="a"\r\n\r\n1\r\n--b--';
  const probe = new Response(body, {
    headers: { "content-type": "multipart/form-data; boundary=b" },
  });
  vi.stubGlobal("FormData", (await probe.formData()).constructor);
}

export const nodeFile = (name: string, content: string, type: string) =>
  new NodeFile([content], name, { type }) as unknown as File;
