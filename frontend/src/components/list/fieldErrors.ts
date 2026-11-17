// Field errors from the server (422, D-048): translated next to the form field they belong
// to (FR-LIST-06). The server sends a code and parameters, never finished sentences
// (NFR-I18N-08), e.g. {field: "capacity", code: "less_than_equal", params: {le: 60}}.
import type { FormInstance } from "antd";

import { type FieldError, isApiError } from "../../api/problem";
import { resources } from "../../i18n/resources";
import type { useT } from "../../i18n/useT";

type Translate = ReturnType<typeof useT>["t"];
type FieldCode = keyof (typeof resources)["en"]["errors"]["field"];

/** Server codes that share one message. */
const ALIASES: Record<string, FieldCode> = {
  int_parsing: "number",
  int_type: "number",
  float_parsing: "number",
  float_type: "number",
  int_from_float: "number",
  literal_error: "enum",
};

function isFieldCode(code: string): code is FieldCode {
  return Object.hasOwn(resources.en.errors.field, code);
}

/** The translated message for one field error ("This value is not valid." for unknown codes). */
export function fieldErrorText(error: FieldError, t: Translate): string {
  const raw = error.code ?? "invalid";
  const code = ALIASES[raw] ?? raw;
  return t(`errors:field.${isFieldCode(code) ? code : "invalid"}`, { ...(error.params ?? {}) });
}

/**
 * Show a failed save's field errors next to the form's fields. Returns true if at least one
 * was shown (then no other message is needed). Errors for other fields are left to the caller.
 */
export function showFieldErrors(
  form: FormInstance,
  error: unknown,
  fields: readonly string[],
  t: Translate,
): boolean {
  if (!isApiError(error)) {
    return false;
  }
  const shown = error.fieldErrors
    .filter((fieldError) => fields.includes(fieldError.field))
    .map((fieldError) => ({ name: fieldError.field, errors: [fieldErrorText(fieldError, t)] }));
  form.setFields(shown);
  return shown.length > 0;
}

/** One line for a failed action: its first field error if any, else the error's kind. */
export function errorText(error: unknown, t: Translate): string {
  if (isApiError(error)) {
    const first = error.fieldErrors[0];
    return first ? fieldErrorText(first, t) : t(`errors:kind.${error.kind}`);
  }
  return t("errors:kind.http");
}
