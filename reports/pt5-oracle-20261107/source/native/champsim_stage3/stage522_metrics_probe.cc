#include <stage522_metrics.h>
#include <iostream>
#include <stdexcept>
#include <string>
int main(int argc, char** argv) {
  const bool expect_old_failure = argc == 2 && std::string(argv[1]) == "expect-old-null-error";
  pim::mmu::PrefetchAudit a;
  a.instruction = 9; a.operand_role = 1; a.outcome = "timely"; a.issued = 10;
  try {
    const auto result = pim::ooo::stage522::prefetch_roles({a}, 8);
    if (expect_old_failure || result["matrix"]["timely"] != 1 || result["matrix"]["issued"] != 1)
      throw std::runtime_error("unexpected reporting result");
    std::cout << "fixed nonempty role reporting passed\n";
  } catch (const nlohmann::json::type_error& error) {
    if (!expect_old_failure || error.id != 306) throw;
    std::cout << "reproduced old nonempty role JSON error 306\n";
  }
}
