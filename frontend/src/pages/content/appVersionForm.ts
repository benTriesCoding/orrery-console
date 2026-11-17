// The app version form (FR-APP-04): values, the POST body and the rules, kept apart from the
// components so they can be tested on their own. The browser checks what the server checks
// (D-156), including "higher than the latest code of this app and platform" when it knows
// that code; the server checks it again.
import type { Rule } from "antd/es/form";

import type { AppKind, AppPlatform, AppVersion, AppVersionIn } from "../../api/types";
import type { useT } from "../../i18n/useT";

type Translate = ReturnType<typeof useT>["t"];

export const APP_KINDS = ["rider", "driver"] as const satisfies readonly AppKind[];
export const APP_PLATFORMS = ["android", "ios"] as const satisfies readonly AppPlatform[];
export const VERSION_FIELDS = [
  "app",
  "platform",
  "version_name",
  "version_code",
  "min_required_code",
  "download_url",
  "release_notes",
] as const;
export type VersionField = (typeof VERSION_FIELDS)[number];

export const VERSION_CODE_MAX = 2_100_000_000;
export const RELEASE_NOTES_MAX = 2000;
const VERSION_NAME = /^[0-9A-Za-z][0-9A-Za-z.+-]*$/;
const HTTPS = /^https:\/\/[^\s/?#]+\S*$/i;

export interface VersionFormValues {
  app: AppKind;
  platform: AppPlatform;
  version_name: string;
  version_code: number | null;
  min_required_code: number | null;
  download_url: string;
  release_notes: string;
}

export function newVersionValues(): VersionFormValues {
  return {
    app: "rider",
    platform: "android",
    version_name: "",
    version_code: null,
    min_required_code: null,
    download_url: "",
    release_notes: "",
  };
}

export function versionValues(version: AppVersion): VersionFormValues {
  return {
    app: version.app,
    platform: version.platform,
    version_name: version.version_name,
    version_code: version.version_code,
    min_required_code: version.min_required_code,
    download_url: version.download_url,
    release_notes: version.release_notes ?? "",
  };
}

export function toVersionIn(values: VersionFormValues): AppVersionIn {
  return {
    app: values.app,
    platform: values.platform,
    version_name: values.version_name.trim(),
    version_code: values.version_code ?? 0,
    min_required_code: values.min_required_code ?? 0,
    download_url: values.download_url.trim(),
    release_notes: values.release_notes.trim() || null,
  };
}

/** The latest version of an app on a platform, from the current versions. */
export function latestOf(
  current: readonly AppVersion[],
  app: AppKind,
  platform: AppPlatform,
): AppVersion | undefined {
  return current.find((version) => version.app === app && version.platform === platform);
}

export function versionRules(
  t: Translate,
  current: readonly AppVersion[],
): Record<VersionField, Rule[]> {
  const required: Rule = { required: true, message: t("errors:field.missing") };
  return {
    app: [required],
    platform: [required],
    version_name: [
      { ...required, whitespace: true },
      { max: 20, message: t("errors:field.string_too_long", { max_length: 20 }) },
      { pattern: VERSION_NAME, message: t("errors:field.string_pattern_mismatch") },
    ],
    version_code: [
      required,
      ({ getFieldValue }) => ({
        validator: (_rule, code: number | null) => {
          const latest = latestOf(current, getFieldValue("app"), getFieldValue("platform"));
          return latest && code !== null && code <= latest.version_code
            ? Promise.reject(
                new Error(
                  t("errors:field.version_code_not_higher", { latest: latest.version_code }),
                ),
              )
            : Promise.resolve();
        },
      }),
    ],
    min_required_code: [
      required,
      ({ getFieldValue }) => ({
        validator: (_rule, minimum: number | null) => {
          const code = getFieldValue("version_code") as number | null;
          return code !== null && minimum !== null && minimum > code
            ? Promise.reject(new Error(t("errors:field.min_above_version", { max: code })))
            : Promise.resolve();
        },
      }),
    ],
    download_url: [
      { ...required, whitespace: true },
      { pattern: HTTPS, message: t("errors:field.https_url") },
      { max: 500, message: t("errors:field.string_too_long", { max_length: 500 }) },
    ],
    release_notes: [
      {
        max: RELEASE_NOTES_MAX,
        message: t("errors:field.string_too_long", { max_length: RELEASE_NOTES_MAX }),
      },
    ],
  };
}
