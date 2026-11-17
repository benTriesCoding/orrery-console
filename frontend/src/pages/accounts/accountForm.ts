// The account form's rules and values (FR-USER-02, D-132), kept apart from the components so
// they can be tested on their own. The browser checks what the server checks, with the same
// messages (errors:field.*); the server also checks that the regions and the operator exist.
//
// Which fields apply depends on the role: administrators have no regions (they work in every
// region) and no operator; operator accounts have exactly one region and an operator of it;
// region and counselor accounts have at least one region and no operator.
import type { Rule } from "antd/es/form";

import type { AccountIn, AccountUpdate, AdminAccount, Role } from "../../api/types";
import type { ChipTone } from "../../components/list/StatusChip";
import type { useT } from "../../i18n/useT";

type Translate = ReturnType<typeof useT>["t"];

export const ROLES: readonly Role[] = ["admin", "region", "operator", "counselor"];
export const LOCALES = ["en", "ko"] as const;

/** The fields of an account that can be edited later; also the server's field names. */
export const DETAIL_FIELDS = [
  "display_name",
  "role",
  "region_ids",
  "affiliation_operator_id",
  "locale",
] as const;
/** The fields of the Register form: the details plus username and temporary password. */
export const NEW_ACCOUNT_FIELDS = [
  "username",
  "password",
  "password_confirm",
  ...DETAIL_FIELDS,
] as const;

export interface AccountFormValues {
  username?: string;
  password?: string;
  password_confirm?: string;
  display_name: string;
  role: Role;
  region_ids: string[];
  affiliation_operator_id: string | null;
  locale: string;
}

/** The status tabs: the is_active filter's values in the URL. */
export const ACCOUNT_STATUSES = ["true", "false"] as const;
export const ACCOUNT_TONE: Record<"active" | "inactive", ChipTone> = {
  active: "positive",
  inactive: "neutral",
};

export const USERNAME_PATTERN = /^[a-z0-9][a-z0-9._-]{2,39}$/;
export const PASSWORD_MIN = 10; // NFR-SEC-01
const PASSWORD_MAX = 128;
const NAME_MAX = 60;

/** A new account's starting values: a region officer in the region the user is working in. */
export function newAccountValues(regionId: string | undefined): Partial<AccountFormValues> {
  return {
    role: "region",
    region_ids: regionId ? [regionId] : [],
    affiliation_operator_id: null,
    locale: "en",
  };
}

/** A stored account as form values. */
export function accountValues(account: AdminAccount): AccountFormValues {
  return {
    display_name: account.display_name,
    role: account.role,
    region_ids: [...account.region_ids],
    affiliation_operator_id: account.affiliation_operator_id,
    locale: account.locale,
  };
}

/**
 * The values once the role has changed: admins lose their regions, operator accounts keep
 * one region, and only operator accounts keep an operator.
 */
export function valuesForRole(values: AccountFormValues): Partial<AccountFormValues> {
  const regions = values.region_ids ?? [];
  return {
    region_ids:
      values.role === "admin" ? [] : values.role === "operator" ? regions.slice(0, 1) : regions,
    affiliation_operator_id: values.role === "operator" ? values.affiliation_operator_id : null,
  };
}

function cleaned(values: AccountFormValues) {
  const fixed = { ...values, ...valuesForRole(values) };
  return {
    display_name: fixed.display_name.trim(),
    role: fixed.role,
    region_ids: fixed.region_ids,
    affiliation_operator_id: fixed.affiliation_operator_id ?? null,
    locale: fixed.locale,
  };
}

/** The body of POST /accounts. */
export function toAccountIn(values: AccountFormValues): AccountIn {
  return {
    username: values.username ?? "",
    password: values.password ?? "",
    ...cleaned(values),
  };
}

function sameRegions(a: readonly string[], b: readonly string[]): boolean {
  return a.length === b.length && a.every((id, index) => id === b[index]);
}

/** The body of PATCH /accounts/{id}: only the fields that changed (empty = nothing to save). */
export function changedAccountFields(
  account: AdminAccount,
  values: AccountFormValues,
): AccountUpdate {
  const next = cleaned(values);
  const stored = accountValues(account);
  const changes: AccountUpdate = {};
  if (next.display_name !== stored.display_name) changes.display_name = next.display_name;
  if (next.role !== stored.role) changes.role = next.role;
  if (!sameRegions(next.region_ids, stored.region_ids)) changes.region_ids = next.region_ids;
  if (next.affiliation_operator_id !== stored.affiliation_operator_id) {
    changes.affiliation_operator_id = next.affiliation_operator_id;
  }
  if (next.locale !== stored.locale) changes.locale = next.locale;
  return changes;
}

/** The browser-side rules; `role` is the role chosen in the form right now. */
export function accountRules(
  t: Translate,
  role: Role | undefined,
): Record<(typeof NEW_ACCOUNT_FIELDS)[number], Rule[]> {
  const required: Rule = { required: true, whitespace: true, message: t("errors:field.missing") };
  return {
    username: [
      required,
      { pattern: USERNAME_PATTERN, message: t("errors:field.string_pattern_mismatch") },
    ],
    password: [
      { required: true, message: t("errors:field.missing") },
      {
        min: PASSWORD_MIN,
        message: t("errors:field.string_too_short", { min_length: PASSWORD_MIN }),
      },
      {
        max: PASSWORD_MAX,
        message: t("errors:field.string_too_long", { max_length: PASSWORD_MAX }),
      },
    ],
    password_confirm: [
      { required: true, message: t("errors:field.missing") },
      ({ getFieldValue }) => ({
        validator: (_rule, value: string | undefined) =>
          !value || value === getFieldValue("password")
            ? Promise.resolve()
            : Promise.reject(new Error(t("accounts:passwordMismatch"))),
      }),
    ],
    display_name: [
      required,
      { max: NAME_MAX, message: t("errors:field.string_too_long", { max_length: NAME_MAX }) },
    ],
    role: [{ required: true, message: t("errors:field.missing") }],
    region_ids:
      role === "admin"
        ? []
        : [{ required: true, type: "array", min: 1, message: t("errors:field.missing") }],
    affiliation_operator_id:
      role === "operator" ? [{ required: true, message: t("errors:field.unknown_operator") }] : [],
    locale: [{ required: true, message: t("errors:field.missing") }],
  };
}
