// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from "vitest";
import { factSummary, factText, factTree, leafCount } from "./facts";

const LINUX = {
  ansible_distribution: "Fedora",
  ansible_distribution_version: "43",
  ansible_kernel: "6.18.3",
  ansible_architecture: "x86_64",
  ansible_processor_vcpus: 4,
  ansible_memtotal_mb: 7936,
  ansible_fqdn: "web1.example.com",
  ansible_all_ipv4_addresses: ["192.0.2.10"],
  ansible_all_ipv6_addresses: ["fe80::1", "2001:db8::10"],
  ansible_virtualization_type: "kvm",
  ansible_virtualization_role: "guest",
  ansible_python_version: "3.14.2",
  ansible_eth0: { ipv4: { address: "192.0.2.10" }, mtu: 1500 },
};

describe("fact summary", () => {
  it("shows what a Linux host is", () => {
    expect(factSummary(LINUX)).toEqual([
      ["Operating system", "Fedora 43"],
      ["Kernel", "6.18.3"],
      ["Architecture", "x86_64"],
      ["CPUs", "4"],
      ["Memory", "7.8 GiB"],
      ["FQDN", "web1.example.com"],
      ["IP addresses", "192.0.2.10, 2001:db8::10"],
      ["Virtualization", "kvm (guest)"],
      ["Python", "3.14.2"],
    ]);
  });

  it("names Windows by its own fact and leaves out what's missing", () => {
    expect(
      factSummary({
        ansible_os_name: "Microsoft Windows Server 2025 Datacenter",
        ansible_distribution: "Microsoft Windows Server 2025 Datacenter",
        ansible_memtotal_mb: 512,
        ansible_virtualization_type: "NA",
      }),
    ).toEqual([
      ["Operating system", "Microsoft Windows Server 2025 Datacenter"],
      ["Memory", "512 MiB"],
    ]);
    expect(factSummary({})).toEqual([]);
  });
});

describe("fact tree", () => {
  it("sorts the facts and keeps lists in order", () => {
    const tree = factTree({ b: [3, 1], a: { y: true, x: null } });
    expect(tree).toEqual([
      {
        id: "a",
        key: "a",
        children: [
          { id: "a.x", key: "x", value: "null" },
          { id: "a.y", key: "y", value: "true" },
        ],
      },
      {
        id: "b",
        key: "b",
        children: [
          { id: "b.0", key: "0", value: "3" },
          { id: "b.1", key: "1", value: "1" },
        ],
      },
    ]);
    expect(leafCount(tree)).toBe(4);
  });

  it("finds entries by path or value, with their branches", () => {
    const byValue = factTree(LINUX, "192.0.2.10");
    expect(byValue.map((n) => n.key)).toEqual(["ansible_all_ipv4_addresses", "ansible_eth0"]);
    expect(leafCount(byValue)).toBe(2);
    const byPath = factTree(LINUX, "ETH0");
    expect(leafCount(byPath)).toBe(2);
    expect(factTree(LINUX, "nothing like it")).toEqual([]);
    expect(factTree({ empty: {} }, "emp")).toEqual([{ id: "empty", key: "empty", children: [] }]);
  });

  it("shows values as text", () => {
    expect([factText("a b"), factText(1), factText([1, "x"]), factText(undefined)]).toEqual([
      "a b",
      "1",
      '[1,"x"]',
      "",
    ]);
  });
});
