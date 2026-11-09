import { describe, expect, it } from "vitest";
import { pageNumbers } from "./components/Pager";

describe("page numbers", () => {
  it("shows the ends and the pages around the current one", () => {
    expect(pageNumbers(1, 19)).toEqual([1, 2, 3, null, 19]);
    expect(pageNumbers(10, 19)).toEqual([1, null, 9, 10, 11, null, 19]);
    expect(pageNumbers(19, 19)).toEqual([1, null, 17, 18, 19]);
    expect(pageNumbers(2, 4)).toEqual([1, 2, 3, 4]);
    expect(pageNumbers(1, 1)).toEqual([1]);
  });
});
