// The logged-in user's favorite pages (FR-SHELL-02), for the star next to a page title and
// the sidebar's Favorites tab. Stored per user on the server (GET/PUT /auth/me/favorites);
// only pages of the navigation that the user may open are shown, in the order they were
// starred, so a page removed later or a page of another role's module simply does not appear.
import { useFavorites, useSaveFavorites } from "../api/queries";
import { useCurrentUser } from "../auth/authContext";
import { PAGES, type PageEntry, type PageKey } from "./navigation";

export interface FavoritePages {
  /** The starred pages the user may open, in starred order. */
  pages: PageEntry[];
  /** False until the list has loaded (the star is not shown before). */
  ready: boolean;
  isFavorite: (key: PageKey) => boolean;
  /** Star or unstar a page; rejects (and restores the list) if the server refuses. */
  toggle: (key: PageKey) => Promise<unknown>;
  saving: boolean;
}

export function useFavoritePages(): FavoritePages {
  const user = useCurrentUser();
  const favorites = useFavorites(user.id);
  const save = useSaveFavorites(user.id);
  const keys = favorites.data ?? [];

  const pages = keys
    .map((key) => PAGES.find((page) => page.key === key))
    .filter(
      (page): page is PageEntry =>
        page !== undefined && user.permissions.includes(page.module.permission),
    );
  const isFavorite = (key: PageKey) => keys.includes(key);
  const toggle = (key: PageKey) =>
    save.mutateAsync(isFavorite(key) ? keys.filter((item) => item !== key) : [...keys, key]);

  return { pages, ready: favorites.isSuccess, isFavorite, toggle, saving: save.isPending };
}
