import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Table } from "antd";
import { beforeEach, describe, expect, it } from "vitest";

import { BrandMark } from "../components/BrandMark";
import { applyLocale } from "../i18n";
import { useT } from "../i18n/useT";
import { jsonResponse, META_CONFIG, mockFetch } from "../test/fetch";
import { renderWithQuery } from "../test/render";
import { ConfigGate } from "./ConfigGate";

function VehiclesTitle() {
  const { t } = useT();
  return <span>{t("shell:page.vehicles")}</span>;
}

beforeEach(() => {
  applyLocale("en");
  document.title = "";
});

describe("ConfigGate", () => {
  it("shows a spinner, then the app with the configured brand", async () => {
    mockFetch(() => jsonResponse(META_CONFIG));

    renderWithQuery(
      <ConfigGate>
        <BrandMark />
      </ConfigGate>,
    );

    expect(screen.getByRole("status")).toHaveTextContent("Loading…");
    expect(await screen.findByText("Test Console")).toBeInTheDocument();
    expect(document.title).toBe("Test Console");
    expect(document.querySelector("link[rel='icon']")?.getAttribute("href")).toMatch(
      /^data:image\/svg\+xml,/,
    );
  });

  it("switches to the configured default language", async () => {
    mockFetch(() =>
      jsonResponse({ ...META_CONFIG, locales: { supported: ["en", "ko"], default: "ko" } }),
    );

    renderWithQuery(
      <ConfigGate>
        <VehiclesTitle />
      </ConfigGate>,
    );

    expect(await screen.findByText("차량 관리")).toBeInTheDocument();
    expect(document.documentElement.lang).toBe("ko");
  });

  it("shows a translated error with Retry when the backend cannot be reached", async () => {
    let backendUp = false;
    mockFetch(() => (backendUp ? jsonResponse(META_CONFIG) : new Response("", { status: 500 })));

    renderWithQuery(
      <ConfigGate>
        <BrandMark />
      </ConfigGate>,
    );

    expect(
      await screen.findByText("The server cannot be reached. Check the connection and try again."),
    ).toBeInTheDocument();

    backendUp = true;
    await userEvent.click(screen.getByRole("button", { name: "Retry" }));

    expect(await screen.findByText("Test Console")).toBeInTheDocument();
  });

  it("gives Ant Design's empty tables our translated No data", async () => {
    mockFetch(() =>
      jsonResponse({ ...META_CONFIG, locales: { supported: ["en", "ko"], default: "ko" } }),
    );

    renderWithQuery(
      <ConfigGate>
        <Table dataSource={[]} columns={[{ title: "Plate", dataIndex: "plate" }]} />
      </ConfigGate>,
    );

    expect(
      await screen.findByText("데이터가 없습니다", { selector: ".ant-empty-description" }),
    ).toBeInTheDocument();
  });
});
