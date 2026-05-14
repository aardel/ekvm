#include <atomic>
#include <chrono>
#include <condition_variable>
#include <csignal>
#include <cstdint>
#include <iostream>
#include <mutex>
#include <optional>
#include <pqrs/karabiner/driverkit/virtual_hid_device_driver.hpp>
#include <pqrs/karabiner/driverkit/virtual_hid_device_service.hpp>
#include <pqrs/local_datagram.hpp>
#include <sstream>
#include <string>
#include <thread>

namespace {

namespace driver = pqrs::karabiner::driverkit::virtual_hid_device_driver;
namespace service = pqrs::karabiner::driverkit::virtual_hid_device_service;

std::atomic<bool> exit_requested(false);

std::optional<uint16_t> vk_to_hid_usage(uint16_t vk) {
  if (0x41 <= vk && vk <= 0x5a) {
    return static_cast<uint16_t>(0x04 + (vk - 0x41));
  }
  if (0x31 <= vk && vk <= 0x39) {
    return static_cast<uint16_t>(0x1e + (vk - 0x31));
  }

  switch (vk) {
  case 0x30: return 0x27;
  case 0x0d: return 0x28;
  case 0x1b: return 0x29;
  case 0x08: return 0x2a;
  case 0x09: return 0x2b;
  case 0x20: return 0x2c;
  case 0xbd: return 0x2d;
  case 0xbb: return 0x2e;
  case 0xdb: return 0x2f;
  case 0xdd: return 0x30;
  case 0xdc: return 0x31;
  case 0xba: return 0x33;
  case 0xde: return 0x34;
  case 0xc0: return 0x35;
  case 0xbc: return 0x36;
  case 0xbe: return 0x37;
  case 0xbf: return 0x38;
  case 0x25: return 0x50;
  case 0x26: return 0x52;
  case 0x27: return 0x4f;
  case 0x28: return 0x51;
  case 0x24: return 0x4a;
  case 0x23: return 0x4d;
  case 0x21: return 0x4b;
  case 0x22: return 0x4e;
  case 0x2d: return 0x49;
  case 0x2e: return 0x4c;
  default:
    if (0x70 <= vk && vk <= 0x7b) {
      return static_cast<uint16_t>(0x3a + (vk - 0x70));
    }
    return std::nullopt;
  }
}

std::optional<driver::hid_report::modifier> vk_to_modifier(uint16_t vk) {
  using modifier = driver::hid_report::modifier;
  switch (vk) {
  case 0x10:
  case 0xa0: return modifier::left_shift;
  case 0xa1: return modifier::right_shift;
  case 0x11:
  case 0xa2: return modifier::left_control;
  case 0xa3: return modifier::right_control;
  case 0x12:
  case 0xa4: return modifier::left_option;
  case 0xa5: return modifier::right_option;
  case 0x5b: return modifier::left_command;
  case 0x5c: return modifier::right_command;
  default: return std::nullopt;
  }
}

uint8_t button_to_virtual_hid_button(uint8_t button) {
  return static_cast<uint8_t>(button + 1);
}

template <typename T>
std::string to_text(const T& value) {
  std::ostringstream out;
  out << value;
  return out.str();
}

class helper final {
public:
  helper() {
    client_ = std::make_unique<service::client>();

    client_->connected.connect([this] {
      service::virtual_hid_keyboard_parameters parameters;
      parameters.set_country_code(pqrs::hid::country_code::us);
      client_->async_virtual_hid_keyboard_initialize(parameters);
      client_->async_virtual_hid_pointing_initialize();
    });

    client_->connect_failed.connect([this](auto&& error_code) {
      std::lock_guard<std::mutex> lock(mutex_);
      last_error_ = "connect_failed " + to_text(error_code);
      ready_cv_.notify_all();
    });

    client_->error_occurred.connect([this](auto&& error_code) {
      std::lock_guard<std::mutex> lock(mutex_);
      last_error_ = "error_occurred " + to_text(error_code);
      ready_cv_.notify_all();
    });

    client_->virtual_hid_keyboard_ready.connect([this](auto&& ready) {
      std::lock_guard<std::mutex> lock(mutex_);
      keyboard_ready_ = ready;
      ready_cv_.notify_all();
    });

    client_->virtual_hid_pointing_ready.connect([this](auto&& ready) {
      std::lock_guard<std::mutex> lock(mutex_);
      pointing_ready_ = ready;
      ready_cv_.notify_all();
    });
  }

  ~helper() {
    client_ = nullptr;
  }

  void start() {
    client_->async_start();
  }

  bool wait_ready(std::chrono::milliseconds timeout) {
    std::unique_lock<std::mutex> lock(mutex_);
    return ready_cv_.wait_for(lock, timeout, [this] {
      return (keyboard_ready_ && pointing_ready_) || last_error_.has_value();
    });
  }

  bool ready() const {
    std::lock_guard<std::mutex> lock(mutex_);
    return keyboard_ready_ && pointing_ready_;
  }

  std::string status() const {
    std::lock_guard<std::mutex> lock(mutex_);
    std::ostringstream out;
    out << "keyboard_ready=" << keyboard_ready_ << " pointing_ready=" << pointing_ready_;
    if (last_error_) {
      out << " last_error=" << *last_error_;
    }
    return out.str();
  }

  void post_key(uint16_t vk, bool up) {
    std::lock_guard<std::mutex> lock(mutex_);
    if (auto modifier = vk_to_modifier(vk)) {
      if (up) {
        keyboard_modifiers_.erase(*modifier);
      } else {
        keyboard_modifiers_.insert(*modifier);
      }
    } else if (auto usage = vk_to_hid_usage(vk)) {
      if (up) {
        keyboard_keys_.erase(*usage);
      } else {
        keyboard_keys_.insert(*usage);
      }
    } else {
      std::cout << "ERR unsupported_vk 0x" << std::hex << vk << std::dec << std::endl;
      return;
    }

    driver::hid_report::keyboard_input report;
    report.modifiers = keyboard_modifiers_;
    report.keys = keyboard_keys_;
    client_->async_post_report(report);
    std::cout << "OK key" << std::endl;
  }

  void post_mouse_move(int dx, int dy) {
    std::lock_guard<std::mutex> lock(mutex_);
    driver::hid_report::pointing_input report;
    report.buttons = mouse_buttons_;
    report.x = static_cast<uint8_t>(static_cast<int8_t>(clamp_i8(dx)));
    report.y = static_cast<uint8_t>(static_cast<int8_t>(clamp_i8(dy)));
    client_->async_post_report(report);
    std::cout << "OK mouse_move" << std::endl;
  }

  void post_mouse_button(uint8_t button, bool up) {
    std::lock_guard<std::mutex> lock(mutex_);
    auto virtual_button = button_to_virtual_hid_button(button);
    if (up) {
      mouse_buttons_.erase(virtual_button);
    } else {
      mouse_buttons_.insert(virtual_button);
    }

    driver::hid_report::pointing_input report;
    report.buttons = mouse_buttons_;
    client_->async_post_report(report);
    std::cout << "OK mouse_button" << std::endl;
  }

private:
  static int clamp_i8(int value) {
    if (value < -127) {
      return -127;
    }
    if (value > 127) {
      return 127;
    }
    return value;
  }

  std::unique_ptr<service::client> client_;
  mutable std::mutex mutex_;
  std::condition_variable ready_cv_;
  bool keyboard_ready_{false};
  bool pointing_ready_{false};
  std::optional<std::string> last_error_;
  driver::hid_report::modifiers keyboard_modifiers_;
  driver::hid_report::keys keyboard_keys_;
  driver::hid_report::buttons mouse_buttons_;
};

uint16_t parse_u16(const std::string& raw) {
  return static_cast<uint16_t>(std::stoul(raw, nullptr, 0));
}

int run_stdio(helper& h) {
  std::cout << "READY " << h.status() << std::endl;
  std::string line;
  while (!exit_requested && std::getline(std::cin, line)) {
    std::istringstream in(line);
    std::string command;
    in >> command;

    if (command == "PING") {
      std::cout << "PONG " << h.status() << std::endl;
    } else if (command == "KEY") {
      std::string raw_vk;
      std::string transition;
      in >> raw_vk >> transition;
      h.post_key(parse_u16(raw_vk), transition == "up");
    } else if (command == "REL") {
      int dx = 0;
      int dy = 0;
      in >> dx >> dy;
      h.post_mouse_move(dx, dy);
    } else if (command == "BTN") {
      int button = 0;
      std::string transition;
      in >> button >> transition;
      if (button < 0 || button > 2) {
        std::cout << "ERR invalid_button" << std::endl;
      } else {
        h.post_mouse_button(static_cast<uint8_t>(button), transition == "up");
      }
    } else if (command == "QUIT") {
      return 0;
    } else if (!command.empty()) {
      std::cout << "ERR unknown_command" << std::endl;
    }
  }
  return 0;
}

} // namespace

int main(int argc, const char* argv[]) {
  std::signal(SIGINT, [](int) {
    exit_requested = true;
  });

  pqrs::dispatcher::extra::initialize_shared_dispatcher();

  helper h;
  h.start();
  h.wait_ready(std::chrono::milliseconds(5000));

  std::string mode = argc > 1 ? argv[1] : "probe";
  int exit_code = 0;
  if (mode == "probe") {
    std::cout << h.status() << std::endl;
    exit_code = h.ready() ? 0 : 1;
  } else if (mode == "stdio") {
    if (!h.ready()) {
      std::cerr << "not ready: " << h.status() << std::endl;
      exit_code = 1;
    } else {
      exit_code = run_stdio(h);
    }
  } else {
    std::cerr << "usage: ekvm-virtual-hid-helper probe|stdio" << std::endl;
    exit_code = 2;
  }

  std::this_thread::sleep_for(std::chrono::milliseconds(250));
  pqrs::dispatcher::extra::terminate_shared_dispatcher();
  return exit_code;
}
