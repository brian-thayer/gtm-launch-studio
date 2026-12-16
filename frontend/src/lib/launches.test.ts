import { describe, expect, it } from "vitest";
import { launchDetailFixture, adminMe, peytonMe, priyaMe, viewerMe } from "@/test/fixtures";
import { canManageLaunch } from "./launches";

describe("canManageLaunch", () => {
  const { members } = launchDetailFixture;

  it("is true for an owner of the launch", () => {
    expect(canManageLaunch(priyaMe, members)).toBe(true);
  });

  it("is false for a member who is not an owner", () => {
    expect(canManageLaunch(peytonMe, members)).toBe(false);
  });

  it("is true for an administrator who is not a member", () => {
    expect(canManageLaunch(adminMe, members)).toBe(true);
  });

  it("is false for a person who is not in the launch", () => {
    expect(canManageLaunch(viewerMe, members)).toBe(false);
  });

  it("is false when nobody is signed in or the launch has not loaded", () => {
    expect(canManageLaunch(null, members)).toBe(false);
    expect(canManageLaunch(undefined, members)).toBe(false);
    expect(canManageLaunch(peytonMe, [])).toBe(false);
  });
});
