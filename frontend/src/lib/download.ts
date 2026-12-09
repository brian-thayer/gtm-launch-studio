/** The file name the server chose: `Content-Disposition: attachment; filename="brief-v1.pdf"`. */
export function fileNameFrom(response: Response, fallback: string): string {
  const match = /filename="([^"]+)"/.exec(response.headers.get("content-disposition") ?? "");
  return match?.[1] ?? fallback;
}

/** Hand a file that is already in memory to the browser as a download. */
export function saveFile(blob: Blob, fileName: string): void {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = fileName;
  document.body.append(link);
  link.click();
  link.remove();
  // After a moment, so the browser has started the save.
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
