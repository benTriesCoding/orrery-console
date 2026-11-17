// The form of articles, i.e. notices (FR-APP-03) and FAQ items (FR-APP-05): their rules and
// values, kept apart from the components so they can be tested on their own. An FAQ item is a
// notice with a category: its title is the question and its body the answer. The browser
// checks what the server checks, with the same messages (errors:field.*); the server also
// cleans the body (D-146).
import type { Rule } from "antd/es/form";

import type { ArticleKind } from "../../api/queries";
import type { ContentItem, ContentStatus, FaqIn, NoticeIn, NoticeUpdate } from "../../api/types";
import type { ChipTone } from "../../components/list/StatusChip";
import type { useT } from "../../i18n/useT";
import { BODY_TEXT_MAX, htmlText, isBlankHtml, TITLE_MAX, trimTrailingEmpty } from "./richText";

type Translate = ReturnType<typeof useT>["t"];

export interface ArticleKindConfig {
  kind: ArticleKind;
  /** FAQ: a category to fill in, filter by and show. */
  hasCategory: boolean;
}

export const NOTICES: ArticleKindConfig = { kind: "notice", hasCategory: false };
export const FAQ: ArticleKindConfig = { kind: "faq", hasCategory: true };

/** The form's fields; also the server's field names. */
export const ARTICLE_FIELDS = ["locale", "category", "title", "body", "status"] as const;
export type ArticleField = (typeof ARTICLE_FIELDS)[number];

export interface ArticleFormValues {
  locale: string;
  /** FAQ only. */
  category: string;
  title: string;
  body: string;
  /** The ON/OFF switch: true = ON (shown in the rider app). */
  status: boolean;
}

export const CONTENT_STATUSES = ["on", "off"] as const satisfies readonly ContentStatus[];
export const CONTENT_TONE: Record<ContentStatus, ChipTone> = { on: "positive", off: "neutral" };
export const CATEGORY_MAX = 40;

/** A new article: OFF, in the given language (the list's, else the region's own). */
export function newArticleValues(locale: string): ArticleFormValues {
  return { locale, category: "", title: "", body: "", status: false };
}

/** A stored article as form values. */
export function articleValues(item: ContentItem): ArticleFormValues {
  return {
    locale: item.locale,
    category: item.category ?? "",
    title: item.title,
    body: item.body ?? "",
    status: item.status === "on",
  };
}

type ArticleIn = NoticeIn & Partial<Pick<FaqIn, "category">>;

/** The body of POST (an FAQ item's with its category). */
export function toArticleIn(config: ArticleKindConfig, values: ArticleFormValues): ArticleIn {
  const body: ArticleIn = {
    locale: values.locale,
    title: values.title.trim(),
    body: trimTrailingEmpty(values.body),
    status: values.status ? "on" : "off",
  };
  return config.hasCategory ? { ...body, category: values.category.trim() } : body;
}

/** The body of PATCH: only the fields that changed. */
export function changedArticleFields(
  config: ArticleKindConfig,
  item: ContentItem,
  values: ArticleFormValues,
): NoticeUpdate & { category?: string } {
  const next = toArticleIn(config, values);
  const stored = toArticleIn(config, articleValues(item));
  const changes: NoticeUpdate & { category?: string } = {};
  for (const field of ARTICLE_FIELDS) {
    if (field in next && next[field] !== stored[field]) {
      changes[field] = next[field] as never;
    }
  }
  return changes;
}

/** The browser-side rules. */
export function articleRules(
  t: Translate,
  config: ArticleKindConfig,
): Record<ArticleField, Rule[]> {
  return {
    locale: [{ required: true, message: t("errors:field.enum") }],
    category: config.hasCategory
      ? [
          { required: true, whitespace: true, message: t("errors:field.missing") },
          {
            max: CATEGORY_MAX,
            message: t("errors:field.string_too_long", { max_length: CATEGORY_MAX }),
          },
        ]
      : [],
    title: [
      { required: true, whitespace: true, message: t("errors:field.missing") },
      { max: TITLE_MAX, message: t("errors:field.string_too_long", { max_length: TITLE_MAX }) },
    ],
    body: [
      {
        validator: (_rule, value: string | undefined) => {
          if (isBlankHtml(value)) {
            return Promise.reject(new Error(t("errors:field.missing")));
          }
          if (htmlText(value).length > BODY_TEXT_MAX) {
            return Promise.reject(
              new Error(t("errors:field.string_too_long", { max_length: BODY_TEXT_MAX })),
            );
          }
          return Promise.resolve();
        },
      },
    ],
    status: [],
  };
}
