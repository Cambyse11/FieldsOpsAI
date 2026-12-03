import { SseParser } from "./sse";

describe("SseParser", () => {
  it("parses named events with JSON data", () => {
    const parser = new SseParser();
    const events = parser.push('event: run.started\ndata: {"run_id":"r1"}\n\n');
    expect(events).toEqual([{ event: "run.started", data: { run_id: "r1" } }]);
  });

  it("buffers events split across chunks", () => {
    const parser = new SseParser();
    expect(parser.push("event: node.completed\nda")).toEqual([]);
    expect(parser.push('ta: {"node":"classify",')).toEqual([]);
    expect(parser.push('"sequence":1}\n\nevent: x\n')).toEqual([
      { event: "node.completed", data: { node: "classify", sequence: 1 } },
    ]);
  });

  it("handles CRLF, comments, multi-line data and missing event names", () => {
    const parser = new SseParser();
    const events = parser.push(': keep-alive\r\n\r\ndata: {"a":\r\ndata: 1}\r\n\r\n');
    expect(events).toEqual([{ event: "message", data: { a: 1 } }]);
  });

  it("drops blocks without data or with invalid JSON", () => {
    const parser = new SseParser();
    expect(parser.push("event: ping\n\nevent: bad\ndata: {oops\n\n")).toEqual([]);
  });
});
