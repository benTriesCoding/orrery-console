// The star next to a page title (FR-SHELL-02): adds the page to the sidebar's Favorites or
// removes it. It shows the new state at once; if saving fails, the star goes back and an
// error message says why.
import { StarFilled, StarOutlined } from "@ant-design/icons";
import { App as AntApp, Button, Tooltip } from "antd";

import { errorText } from "../../components/list/fieldErrors";
import { useT } from "../../i18n/useT";
import { useFavoritePages } from "../favorites";
import type { PageKey } from "../navigation";

/** The favorites star's colour (amber, like stars elsewhere). */
const STAR_COLOR = "#D97706";

export function FavoriteButton({ pageKey }: { pageKey: PageKey }) {
  const { t } = useT();
  const { message } = AntApp.useApp();
  const favorites = useFavoritePages();
  if (!favorites.ready) {
    return null;
  }
  const starred = favorites.isFavorite(pageKey);
  const label = t(starred ? "shell:favorite.remove" : "shell:favorite.add");

  const toggle = () =>
    favorites.toggle(pageKey).catch((error: unknown) => {
      void message.error(errorText(error, t));
    });

  return (
    <Tooltip title={label}>
      <Button
        type="text"
        size="small"
        aria-label={label}
        aria-pressed={starred}
        icon={starred ? <StarFilled style={{ color: STAR_COLOR }} /> : <StarOutlined />}
        onClick={() => void toggle()}
      />
    </Tooltip>
  );
}
