// The brand from configuration (C-6): the logo if one is configured, otherwise the name.
// Used by the login page and the header. tone="dark" is for dark backgrounds (sidebar).
import { Typography } from "antd";

import { useAppConfig } from "../app/appConfig";

interface BrandMarkProps {
  tone?: "light" | "dark";
  size?: number;
}

export function BrandMark({ tone = "light", size = 18 }: BrandMarkProps) {
  const { brand } = useAppConfig();
  if (brand.logo_url) {
    return <img src={brand.logo_url} alt={brand.name} style={{ height: size * 1.6 }} />;
  }
  return (
    <Typography.Text
      strong
      style={{
        fontSize: size,
        color: tone === "dark" ? "#FFFFFF" : brand.primary_color,
        whiteSpace: "nowrap",
      }}
    >
      {brand.name}
    </Typography.Text>
  );
}
