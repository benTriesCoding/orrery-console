// The shared loading / error / empty / data states (FR-SHELL-08).
import { useQuery } from "@tanstack/react-query";
import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";

import { applyLocale } from "../../i18n";
import { renderWithQuery } from "../../test/render";
import { isEmptyData } from "./isEmptyData";
import { QueryView } from "./QueryView";

function Names({ load }: { load: () => Promise<string[] | { items: string[] }> }) {
  const query = useQuery({ queryKey: ["names"], queryFn: load });
  return (
    <QueryView query={query}>
      {(data) => (
        <ul>
          {(Array.isArray(data) ? data : data.items).map((name) => (
            <li key={name}>{name}</li>
          ))}
        </ul>
      )}
    </QueryView>
  );
}

beforeEach(() => {
  applyLocale("en");
});

describe("QueryView", () => {
  it("shows Loading… first, then the data", async () => {
    renderWithQuery(<Names load={() => Promise.resolve(["Bus 1", "Bus 2"])} />);

    expect(screen.getByRole("status")).toHaveTextContent("Loading…");
    expect(await screen.findByText("Bus 2")).toBeInTheDocument();
  });

  it("shows No data for an empty list or an empty page", async () => {
    renderWithQuery(<Names load={() => Promise.resolve({ items: [] })} />);

    expect(
      await screen.findByText("No data", { selector: ".ant-empty-description" }),
    ).toBeInTheDocument();
  });

  it("shows the error with Retry, and loads again on Retry", async () => {
    let attempts = 0;
    renderWithQuery(
      <Names
        load={() => {
          attempts += 1;
          return attempts === 1 ? Promise.reject(new Error("down")) : Promise.resolve(["Bus 1"]);
        }}
      />,
    );

    await userEvent.click(await screen.findByRole("button", { name: "Retry" }));

    expect(await screen.findByText("Bus 1")).toBeInTheDocument();
    expect(attempts).toBe(2);
  });

  it("speaks the user's language", async () => {
    applyLocale("ko");
    renderWithQuery(<Names load={() => Promise.resolve([])} />);

    expect(
      await screen.findByText("데이터가 없습니다", { selector: ".ant-empty-description" }),
    ).toBeInTheDocument();
  });
});

describe("isEmptyData", () => {
  it("treats empty lists, empty pages and missing data as empty", () => {
    expect(isEmptyData([])).toBe(true);
    expect(isEmptyData({ items: [], total: 0, page: 1, page_size: 20 })).toBe(true);
    expect(isEmptyData(null)).toBe(true);
    expect(isEmptyData(["a"])).toBe(false);
    expect(isEmptyData({ items: ["a"], total: 1 })).toBe(false);
    expect(isEmptyData({ name: "a record" })).toBe(false);
  });
});
