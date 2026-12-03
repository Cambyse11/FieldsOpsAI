import { render, screen } from "@testing-library/react";

import type { Report } from "@/lib/api/schemas";

import { ReportView } from "./report-view";

const report: Report = {
  outcome: "DIAGNOSED",
  summary: "EQ-104 stopped reporting after its modem firmware update.",
  probable_causes: [
    {
      title: "Modem firmware regression",
      confidence: "MEDIUM",
      supporting_evidence_ids: ["E1", "E3"],
      contradicting_evidence_ids: [],
      criteria: [
        { code: "C1", label: "Telemetry anomaly", met: true, source: "DATA", detail: "" },
        { code: "C2", label: "Documented cause", met: false, source: "DOCS", detail: "" },
      ],
    },
  ],
  retrieved_evidence: [{ id: "E1", kind: "telemetry", title: "No data for 9 h", source: {} }],
  model_interpretation: [],
  unsupported_or_missing: ["No field inspection report."],
  documentation_refs: [
    {
      id: "E3",
      document_reference: "TS-GW-001",
      version_number: 2,
      document_title: "Gateway troubleshooting",
      section: "Firmware rollback",
      page_number: 4,
    },
  ],
  historical_incidents: [],
  recommended_actions: ["Check the modem LED status."],
  proposed_intervention: null,
  approval: { intervention_reference: "INT-2026-0001", status: "APPROVED", decided_by: "Ada" },
  execution: {
    intervention_reference: "INT-2026-0001",
    status: "EXECUTED",
    detail: "Restart command accepted.",
    simulated: true,
  },
  errors: [],
  generated_by: "fake",
};

describe("ReportView", () => {
  it("shows causes with evidence, criteria, citations and simulated execution", () => {
    render(<ReportView report={report} />);
    expect(screen.getByText("Modem firmware regression")).toBeInTheDocument();
    expect(screen.getByText("Medium confidence")).toBeInTheDocument();
    expect(screen.getAllByText("E3").length).toBeGreaterThan(0);
    expect(screen.getByLabelText("met")).toBeInTheDocument();
    expect(screen.getByLabelText("not met")).toBeInTheDocument();
    expect(
      screen.getByText("TS-GW-001 v2 — Gateway troubleshooting — Firmware rollback, p. 4"),
    ).toBeInTheDocument();
    expect(screen.getByText("No field inspection report.")).toBeInTheDocument();
    expect(screen.getByTestId("execution")).toHaveTextContent("Executed");
    expect(screen.getByText("simulated")).toBeInTheDocument();
  });
});
