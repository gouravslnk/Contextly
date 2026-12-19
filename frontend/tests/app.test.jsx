import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { formatBytes } from "../src/lib/utils";
import { AuthProvider } from "../src/contexts/AuthContext";
import { AuthPage } from "../src/pages/AuthPage";

describe("Contextly utilities and Auth UI", () => {
  it("formats byte sizes cleanly", () => {
    expect(formatBytes(0)).toBe("0 B");
    expect(formatBytes(1024)).toBe("1.0 KB");
    expect(formatBytes(1048576)).toBe("1.0 MB");
  });

  it("renders login and switches to register mode", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({ ok: false, status: 401, json: async () => ({ detail: "Unauthorized" }) }),
    );
    const qc = new QueryClient();
    render(
      <QueryClientProvider client={qc}>
        <AuthProvider>
          <AuthPage />
        </AuthProvider>
      </QueryClientProvider>,
    );
    await waitFor(() => {
      expect(screen.getByText(/Your Personal AI Knowledge Intelligence Platform/i)).toBeTruthy();
    });
    fireEvent.click(screen.getByRole("button", { name: /^Register$/i }));
    expect(screen.getByLabelText(/Full Name/i)).toBeTruthy();

    const pwInput = screen.getByLabelText(/^Password$/i);
    expect(pwInput.getAttribute("type")).toBe("password");
    fireEvent.click(screen.getByRole("button", { name: /Show password/i }));
    expect(pwInput.getAttribute("type")).toBe("text");
    fireEvent.click(screen.getByRole("button", { name: /Hide password/i }));
    expect(pwInput.getAttribute("type")).toBe("password");
  });
});
