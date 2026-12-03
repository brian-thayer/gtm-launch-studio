/**
 * The body serializer for an endpoint that takes one file. The generated body type calls the binary field a
 * string, so the caller casts the `File` once (`file as unknown as string`) and this sends the real file.
 */
export function fileBodySerializer(body: { file: string }): FormData {
  const form = new FormData();
  form.append("file", body.file as unknown as Blob);
  return form;
}
