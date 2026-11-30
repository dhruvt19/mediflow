import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { LoginForm } from "@/app/login/login-form";
import ErrorPage from "@/app/error";

const { push, refresh } = vi.hoisted(() => ({ push: vi.fn(), refresh: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push, refresh }) }));
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.clearAllMocks(); });

async function signIn() {
  render(<LoginForm />);
  fireEvent.change(screen.getByLabelText("Email"), { target: { value: "synthetic@example.com" } });
  fireEvent.change(screen.getByLabelText("Password"), { target: { value: "synthetic" } });
  await act(async () => fireEvent.submit(screen.getByRole("button", { name: /Sign in/ }).closest("form")!));
}

describe("sign-in transport behavior", () => {
  it("shows a service failure rather than blaming credentials on a network failure", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("SECRET")));
    await signIn();
    expect(screen.getByRole("alert").textContent).toContain("service could not be reached");
    expect(screen.getByRole("alert").textContent).not.toContain("SECRET");
    expect(push).not.toHaveBeenCalled();
  });

  it("preserves a confirmed credential error", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({ message: "Incorrect email or password." }), { status: 401 })));
    await signIn();
    expect(screen.getByRole("alert").textContent).toBe("Incorrect email or password.");
    expect(push).not.toHaveBeenCalled();
  });

  it("only navigates after a readable successful sign-in response", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response('{"ok":true}')));
    await signIn();
    expect(push).toHaveBeenCalledWith("/dashboard");
    expect(refresh).toHaveBeenCalledTimes(1);
  });

  it("does not navigate after a truncated successful response", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response('{"ok":')));
    await signIn();
    expect(screen.getByRole("alert").textContent).toContain("could not be confirmed");
    expect(push).not.toHaveBeenCalled();
  });

  it("renders a safe retry boundary without exposing server exception details", () => {
    const reset = vi.fn();
    render(<ErrorPage error={new Error("SECRET-SERVER-DETAIL")} reset={reset} />);
    expect(screen.getByRole("alert").textContent).not.toContain("SECRET");
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(reset).toHaveBeenCalledTimes(1);
    expect(push).not.toHaveBeenCalled();
  });
});
