// The operator form's rules and values (FR-FLEET-08, NFR-SEC-05), kept apart from the
// components so they can be tested on their own.
//
// The browser checks what the server checks, with the same messages (errors:field.*). The
// licence file is a form field too ("file", the server's field name), so a wrong file shows
// next to it and choosing one counts as an unsaved change. The server still checks the file's
// real type and size.
import type { Rule } from "antd/es/form";

import type { Operator, OperatorDetails, OperatorUpdate } from "../../api/types";
import { type FormatContext, isValidPhone } from "../../format";
import type { useT } from "../../i18n/useT";

type Translate = ReturnType<typeof useT>["t"];

/** The operator's own details; also the server's field names. */
export const DETAIL_FIELDS = ["name", "address", "phone", "business_reg_no"] as const;
/** Every form field: the details and the licence file to upload. */
export const OPERATOR_FIELDS = [...DETAIL_FIELDS, "file"] as const;

export type DetailField = (typeof DETAIL_FIELDS)[number];
export type OperatorFormValues = Pick<OperatorDetails, DetailField> & { file?: File };

export const MAX_LICENSE_MB = 5;
const MAX_LICENSE_BYTES = MAX_LICENSE_MB * 1024 * 1024;
/** What the file chooser offers; the server recognises the type by the file's content. */
export const LICENSE_ACCEPT = ".pdf,.jpg,.jpeg,.png,application/pdf,image/jpeg,image/png";
const LICENSE_TYPES = ["application/pdf", "image/jpeg", "image/png"];
const LICENSE_EXTENSION = /\.(pdf|jpe?g|png)$/i;
const MAX_NAME = 100;
const MAX_ADDRESS = 300;
const MAX_REG_NO = 40;

/** Why the browser refuses a licence file before uploading it, or null if it looks fine. */
export function licenseFileProblem(file: File): "file_type" | "file_too_large" | null {
  const typeOk = file.type ? LICENSE_TYPES.includes(file.type) : LICENSE_EXTENSION.test(file.name);
  if (!typeOk || file.size === 0) {
    return "file_type";
  }
  return file.size > MAX_LICENSE_BYTES ? "file_too_large" : null;
}

/** A stored operator as form values (no file chosen yet). */
export function operatorValues(operator: Operator): OperatorFormValues {
  return {
    name: operator.name,
    address: operator.address,
    phone: operator.phone,
    business_reg_no: operator.business_reg_no,
  };
}

/** The body of POST /operators. */
export function toOperatorDetails(values: OperatorFormValues): OperatorDetails {
  return {
    fleet_type: "drt",
    name: values.name,
    address: values.address,
    phone: values.phone,
    business_reg_no: values.business_reg_no,
  };
}

/** The body of PATCH /operators/{id}: only the details that changed (empty = none). */
export function changedDetails(operator: Operator, values: OperatorFormValues): OperatorUpdate {
  const changes: OperatorUpdate = {};
  for (const field of DETAIL_FIELDS) {
    if (values[field] !== operator[field]) {
      changes[field] = values[field];
    }
  }
  return changes;
}

/**
 * The browser-side rules. `storedPhone` is the phone the form opened with: it may be masked
 * ("042-***-0000") for users without pii.reveal, and stays valid as long as it is unchanged.
 */
export function operatorRules(
  t: Translate,
  { ctx, storedPhone }: { ctx: FormatContext; storedPhone?: string },
): Record<(typeof OPERATOR_FIELDS)[number], Rule[]> {
  const required: Rule = { required: true, whitespace: true, message: t("errors:field.missing") };
  const maxLength = (max: number): Rule => ({
    max,
    message: t("errors:field.string_too_long", { max_length: max }),
  });
  return {
    name: [required, maxLength(MAX_NAME)],
    address: [required, maxLength(MAX_ADDRESS)],
    phone: [
      required,
      {
        validator: (_rule, value: string | undefined) =>
          !value || value === storedPhone || isValidPhone(value, ctx)
            ? Promise.resolve()
            : Promise.reject(new Error(t("errors:field.phone"))),
      },
    ],
    business_reg_no: [required, maxLength(MAX_REG_NO)],
    file: [
      {
        validator: (_rule, value: File | undefined) => {
          const problem = value ? licenseFileProblem(value) : null;
          return problem
            ? Promise.reject(new Error(t(`errors:field.${problem}`, { max_mb: MAX_LICENSE_MB })))
            : Promise.resolve();
        },
      },
    ],
  };
}
