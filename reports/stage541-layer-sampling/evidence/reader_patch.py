"""Host transport only: stdin plus explicit bounded lookahead. No timing edits."""
import hashlib

FROZEN_RUNNER_SHA='e30a3743c062cc0d3b1c701d4bec0c98f131a739ef7a05912f98ac82a4147c27'

def replace_once(s, old, new):
    if s.count(old)!=1:
        raise ValueError('Frozen source changed: '+old[:80])
    return s.replace(old,new,1)

def patch(raw):
    assert hashlib.sha256(raw).hexdigest()==FROZEN_RUNNER_SHA
    s=raw.decode()
    s=replace_once(s,'  explicit TraceLines(const std::string& path) {',
      '  explicit TraceLines(const std::string& path) {\n'
      '    if (path == "-") { standard_input_ = true; return; }')
    s=replace_once(s,'  bool getline(std::string& line) {\n    if (xz_)',
      '  bool getline(std::string& line) {\n'
      '    if (standard_input_) {\n'
      '      const bool found = static_cast<bool>(std::getline(std::cin, line));\n'
      '      require(!std::cin.bad(), "error reading streamed trace"); return found;\n'
      '    }\n    if (xz_)')
    s=replace_once(s,'  std::unique_ptr<XzLines> xz_;',
      '  bool standard_input_ = false;\n  std::unique_ptr<XzLines> xz_;')
    s=replace_once(s,'  u64 instruction_limit = NEVER;\n  json selected_windows',
      '  u64 instruction_limit = header.value("host_instruction_limit", NEVER);\n'
      '  const bool host_bounded = instruction_limit != NEVER;\n'
      '  if (host_bounded) require(wide && measured_decode_tokens == 0 &&\n'
      '    instruction_limit > header.at("measurement_begin_event_seq").get<u64>(),\n'
      '    "invalid host sampling limit");\n  json selected_windows')
    s=replace_once(s,'  if (wide) run.summary["decode_windows"] = selected_windows;',
      '  if (host_bounded) {\n'
      '    require(*event_seq == instruction_limit && run.summary.at("retired").get<u64>() == instruction_limit,\n'
      '            "stream ended before its declared instruction limit");\n'
      '    run.summary["host_sample_limit"] = instruction_limit;\n'
      '  }\n  if (wide) run.summary["decode_windows"] = selected_windows;')
    s=replace_once(s,
      '    TraceLines trace_header(argv[3]); std::string first_line;\n'
      '    if (!trace_header.getline(first_line)) throw std::runtime_error("empty trace");\n'
      '    const auto schema = json::parse(first_line).at("schema").get<std::string>();',
      '    std::string schema = "pim-mixed-trace-v12";\n'
      '    if (std::string(argv[3]) != "-") {\n'
      '      TraceLines trace_header(argv[3]); std::string first_line;\n'
      '      if (!trace_header.getline(first_line)) throw std::runtime_error("empty trace");\n'
      '      schema = json::parse(first_line).at("schema").get<std::string>();\n'
      '    } // stdin is validated once by simulate_trace, without consuming a probe header.')
    return s
