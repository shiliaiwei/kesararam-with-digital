import { describe, expect, it } from "vitest";
import { TEAM_MEMBERS } from "./team-data";

describe("Public team profile data", () => {
  it("does not expose personal email addresses in the client data", () => {
    const serialized = JSON.stringify(TEAM_MEMBERS);
    const containsEmail = /[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/.test(serialized);

    expect(containsEmail).toBe(false);
    for (const member of TEAM_MEMBERS) {
      expect(Object.prototype.hasOwnProperty.call(member, "email")).toBe(false);
    }
  });
});
