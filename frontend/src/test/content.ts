// Test helpers for the App content pages: a builder for notices (invented test data, C-2) and
// fakes of the content endpoints that keep the items in memory and record what was sent.
import type { BulkIn, ContentItem, NoticeIn, NoticeUpdate } from "../api/types";
import { type FetchHandler, jsonResponse, problemResponse } from "./fetch";
import { page } from "./fleet";

const TS = "2026-10-05T00:00:00Z";

export function notice(id: string, changes: Partial<ContentItem> = {}): ContentItem {
  return {
    id,
    region_id: "region-dj",
    created_at: TS,
    updated_at: TS,
    external_ref: null,
    kind: "notice",
    locale: "en",
    title: `Notice ${id}`,
    body: "<p>Invented <strong>test</strong> text.</p>",
    image_url: null,
    link_url: null,
    category: null,
    popup_type: null,
    status: "on",
    sort_order: 0,
    publish_from: null,
    publish_to: null,
    created_by: "user-admin",
    updated_by: "user-admin",
    created_by_name: "Demo Admin",
    updated_by_name: "Demo Admin",
    ...changes,
  };
}

/** What the page sent: list query strings, created bodies, updates, deleted IDs, bulk actions. */
export interface NoticeCalls {
  listQueries: URLSearchParams[];
  created: NoticeIn[];
  updated: { id: string; body: NoticeUpdate }[];
  deleted: string[];
  bulk: BulkIn[];
}

/** POST .../bulk on the in-memory items: every ID must exist (else 404), as on the server. */
async function bulkAction(
  request: Request,
  items: ContentItem[],
  record: BulkIn[],
): Promise<{ response: Response; items: ContentItem[] }> {
  const body = (await request.json()) as BulkIn;
  record.push(body);
  if (!body.ids.every((id) => items.some((item) => item.id === id))) {
    return { response: problemResponse(404, "not-found"), items };
  }
  const checked = new Set(body.ids);
  if (body.action === "delete") {
    return {
      response: jsonResponse({ action: "delete", changed: checked.size }),
      items: items.filter((item) => !checked.has(item.id)),
    };
  }
  const status = body.action;
  const changing = items.filter((item) => checked.has(item.id) && item.status !== status);
  return {
    response: jsonResponse({ action: status, changed: changing.length }),
    items: items.map((item) => (checked.has(item.id) ? { ...item, status } : item)),
  };
}

/** Fake /content/notices: see fakeArticles. */
export function fakeNotices(initial: ContentItem[]) {
  return fakeArticles("notices", "notice", initial);
}

/**
 * Fake one kind of article under /api/v1/content/<path> (notices, faq): the list returns every
 * item (the server's filters are tested in the backend); writes change the in-memory list.
 * FAQ also answer /faq/categories with the categories in use.
 */
export function fakeArticles(path: string, kind: ContentItem["kind"], initial: ContentItem[]) {
  const base = `/api/v1/content/${path}`;
  let items = [...initial];
  const calls: NoticeCalls = { listQueries: [], created: [], updated: [], deleted: [], bulk: [] };
  const routes: Record<string, FetchHandler> = {
    [`GET ${base}`]: (request) => {
      calls.listQueries.push(new URL(request.url).searchParams);
      return jsonResponse(page(items));
    },
    [`POST ${base}`]: async (request) => {
      const body = (await request.json()) as NoticeIn;
      calls.created.push(body);
      const created = notice(`n${items.length + 1}`, { ...body, kind });
      items = [created, ...items];
      return jsonResponse(created, 201);
    },
    [`POST ${base}/bulk`]: async (request) => {
      const result = await bulkAction(request, items, calls.bulk);
      items = result.items;
      return result.response;
    },
    [`GET ${base}/categories`]: () =>
      jsonResponse([...new Set(items.map((item) => item.category).filter(Boolean))].sort()),
  };
  for (const item of initial) {
    routes[`PATCH ${base}/${item.id}`] = async (request) => {
      const body = (await request.json()) as NoticeUpdate;
      calls.updated.push({ id: item.id, body });
      items = items.map((current) =>
        current.id === item.id ? ({ ...current, ...body } as ContentItem) : current,
      );
      return jsonResponse(items.find((current) => current.id === item.id));
    };
    routes[`DELETE ${base}/${item.id}`] = () => {
      if (!items.some((current) => current.id === item.id)) {
        return problemResponse(404, "not-found");
      }
      calls.deleted.push(item.id);
      items = items.filter((current) => current.id !== item.id);
      return new Response(null, { status: 204 });
    };
  }
  return { routes, calls };
}

/** What an ordered content page (Home content, Popups) sent for one kind. */
export interface HomeCalls {
  listQueries: URLSearchParams[];
  created: unknown[];
  updated: { id: string; body: unknown }[];
  uploads: string[];
  imageRemovals: string[];
  moves: { id: string; direction: string }[];
  publishes: number;
  bulk: BulkIn[];
}

/**
 * Fake one kind of home content under /api/v1/content/<path> (banners, spot-bubbles): the list
 * returns every item, writes change them in memory, Publish sends every ON item. New items get
 * the ID `new-<path>`.
 */
export function fakeOrderedContent(
  path: string,
  kind: ContentItem["kind"],
  initial: ContentItem[],
) {
  let items = [...initial];
  let published: { at: string; count: number } | null = null;
  const base = `/api/v1/content/${path}`;
  const newId = `new-${path}`;
  const calls: HomeCalls = {
    listQueries: [],
    created: [],
    updated: [],
    uploads: [],
    imageRemovals: [],
    moves: [],
    publishes: 0,
    bulk: [],
  };
  const find = (id: string) => items.find((item) => item.id === id);
  const onCount = () => items.filter((item) => item.status === "on").length;
  const routes: Record<string, FetchHandler> = {
    [`GET ${base}`]: (request) => {
      calls.listQueries.push(new URL(request.url).searchParams);
      return jsonResponse(page(items));
    },
    [`POST ${base}`]: async (request) => {
      const body = (await request.json()) as Partial<ContentItem>;
      calls.created.push(body);
      const created = notice(newId, { ...body, kind, body: null, created_by_name: "Demo Admin" });
      items = [...items, created];
      return jsonResponse(created, 201);
    },
    [`POST ${base}/bulk`]: async (request) => {
      const result = await bulkAction(request, items, calls.bulk);
      items = result.items;
      return result.response;
    },
    [`GET ${base}/publication`]: () =>
      jsonResponse({
        last: published && {
          kind,
          published_at: published.at,
          published_by: "user-admin",
          published_by_name: "Demo Admin",
          item_count: published.count,
        },
        changed: published === null ? onCount() > 0 : false,
        item_count: onCount(),
      }),
    [`POST ${base}/publish`]: () => {
      calls.publishes += 1;
      published = { at: "2026-10-23T03:00:00Z", count: onCount() };
      return jsonResponse({
        kind,
        published_at: published.at,
        published_by: "user-admin",
        published_by_name: "Demo Admin",
        item_count: published.count,
      });
    },
  };
  for (const id of [...initial.map((item) => item.id), newId]) {
    routes[`PATCH ${base}/${id}`] = async (request) => {
      const body = (await request.json()) as Partial<ContentItem>;
      calls.updated.push({ id, body });
      items = items.map((item) => (item.id === id ? { ...item, ...body } : item));
      return find(id) ? jsonResponse(find(id)) : problemResponse(404, "not-found");
    };
    routes[`PUT ${base}/${id}/image`] = () => {
      calls.uploads.push(id);
      items = items.map((item) =>
        item.id === id ? { ...item, image_url: "local:new.png" } : item,
      );
      return jsonResponse(find(id));
    };
    routes[`DELETE ${base}/${id}/image`] = () => {
      calls.imageRemovals.push(id);
      items = items.map((item) => (item.id === id ? { ...item, image_url: null } : item));
      return jsonResponse(find(id));
    };
    routes[`POST ${base}/${id}/move`] = async (request) => {
      const { direction } = (await request.json()) as { direction: string };
      calls.moves.push({ id, direction });
      return jsonResponse(find(id));
    };
    routes[`GET ${base}/${id}/image`] = () =>
      new Response(new Uint8Array([137, 80, 78, 71]), { headers: { "Content-Type": "image/png" } });
  }
  return { routes, calls };
}
