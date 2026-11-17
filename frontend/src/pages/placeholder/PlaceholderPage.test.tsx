// The stand-in for a page not built yet. Since Phase 11.6 every page of requirements Appendix A is
// built, so no route shows it; it stays for pages added later.
import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";

import { applyLocale } from "../../i18n";
import { PlaceholderPage } from "./PlaceholderPage";

beforeEach(() => applyLocale("en"));

describe("PlaceholderPage", () => {
  it("says a Milestone 2 page comes in a later release", () => {
    render(<PlaceholderPage milestone="M2" />);

    expect(screen.getByText("Planned for a later release")).toBeInTheDocument();
  });
});
