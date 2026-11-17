// File downloads (the Excel exports, FR-LIST-04). The export endpoints answer with the file
// and its name in the Content-Disposition header (<page>_<region>_<YYYYMMDD-HHmm>.xlsx, made
// by the server in the region's time). The browser saves it under that name.
//
//   const name = await downloadFile(
//     api.GET("/api/v1/vehicles/export", { params: { query }, parseAs: "blob" }),
//   );
//
// Errors become ApiError like everywhere else, e.g. 422 "too_many_rows" over 50,000 rows.
import type { ApiResult } from "./client";
import { ApiError } from "./problem";

const FALLBACK_NAME = "export.xlsx";

/** The file name from a Content-Disposition header (RFC 6266; the UTF-8 form wins). */
export function fileNameFrom(disposition: string | null): string | null {
  if (!disposition) {
    return null;
  }
  const encoded = /filename\*\s*=\s*UTF-8''([^;]+)/i.exec(disposition);
  if (encoded?.[1]) {
    try {
      return decodeURIComponent(encoded[1].trim());
    } catch {
      // fall through to the plain form
    }
  }
  const plain =
    /filename\s*=\s*"([^"]+)"/i.exec(disposition) ?? /filename\s*=\s*([^;]+)/i.exec(disposition);
  return plain?.[1]?.trim() ?? null;
}

/** Hand a file to the browser's "save" (an invisible link that is clicked once). */
export function saveBlob(blob: Blob, name: string): void {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.style.display = "none";
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1_000);
}

/** Wait for a download request (parseAs "blob"), save the file and return its name. */
export async function downloadFile(call: Promise<ApiResult<unknown>>): Promise<string> {
  let result: ApiResult<unknown>;
  try {
    result = await call;
  } catch (cause) {
    throw ApiError.network(cause);
  }
  if (!result.response.ok) {
    throw ApiError.fromResponse(result.response, result.error);
  }
  const name = fileNameFrom(result.response.headers.get("Content-Disposition")) ?? FALLBACK_NAME;
  saveBlob(result.data as Blob, name);
  return name;
}
