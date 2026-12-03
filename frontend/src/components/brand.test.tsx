import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { FileText } from "lucide-react";
import { describe, expect, it } from "vitest";
import { brandedTheme } from "@/test/fixtures";
import { brandingHandler } from "@/test/handlers";
import { server } from "@/test/server";
import { BrandIcon, BrandLogo } from "./brand";

function renderWithTheme(ui: React.ReactNode) {
  server.use(brandingHandler(brandedTheme));
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
}

describe("brand images that fail to load", () => {
  it("turn a pictogram into its plain icon, never a broken image", async () => {
    const { container } = renderWithTheme(<BrandIcon slot="welcome" fallback={FileText} />);
    const img = await waitFor(() => {
      const found = container.querySelector('img[data-slot="welcome"]');
      expect(found).not.toBeNull();
      return found!;
    });
    fireEvent.error(img);
    expect(container.querySelector("img")).toBeNull();
    expect(container.querySelector('span[data-slot="welcome"]')).toHaveAttribute("aria-hidden");
  });

  it("hide the logo", async () => {
    renderWithTheme(<BrandLogo />);
    fireEvent.error(await screen.findByTestId("brand-logo"));
    expect(screen.queryByTestId("brand-logo")).not.toBeInTheDocument();
  });
});
