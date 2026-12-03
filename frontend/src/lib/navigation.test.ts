import { safeNext } from "./navigation";

describe("safeNext", () => {
  it.each([
    ["/incidents/INC-2026-0001", "/incidents/INC-2026-0001"],
    ["/approvals?tab=all", "/approvals?tab=all"],
  ])("keeps same-app path %s", (input, expected) => {
    expect(safeNext(input)).toBe(expected);
  });

  it.each([null, "", "https://evil.example", "//evil.example", "/\\evil.example", "javascript:x"])(
    "rejects %s",
    (input) => {
      expect(safeNext(input)).toBe("/");
    },
  );
});
