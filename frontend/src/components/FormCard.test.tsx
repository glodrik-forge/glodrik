// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { FormGroup } from "@patternfly/react-core";
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { MenuSelect } from "./FormCard";

describe("MenuSelect", () => {
  const options = Array.from({ length: 12 }, (_, i) => ({ value: `p${i}`, label: `Project ${i}` }));

  it("keeps the form's label when it can be searched", () => {
    for (const filter of [false, true]) {
      const { unmount } = render(
        <FormGroup label="Project" fieldId="f-project">
          <MenuSelect
            id="f-project"
            value="p1"
            options={options}
            onChange={() => {}}
            filter={filter}
          />
        </FormGroup>,
      );
      const field = screen.getByRole(filter ? "combobox" : "button", { name: "Project" });
      expect(field.id).toBe("f-project");
      unmount();
    }
  });
});
