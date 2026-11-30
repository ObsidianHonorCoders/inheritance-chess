#include "http_api.h"
#include "local_adapters.h"

#include <cstdlib>
#include <iostream>
#include <memory>
#include <stdexcept>
#include <string>

namespace
{
  std::string configured_port_value()
  {
#ifdef _WIN32
    char* raw = nullptr;
    std::size_t length = 0;
    if (_dupenv_s(&raw, &length, "ICHESS_BACKEND_PORT") != 0)
    {
      throw std::runtime_error("Could not read ICHESS_BACKEND_PORT.");
    }
    const std::unique_ptr<char, decltype(&std::free)> value(raw, &std::free);
    if (length > 4097)
    {
      throw std::runtime_error("ICHESS_BACKEND_PORT is too long.");
    }
    return raw == nullptr ? std::string{} : std::string(raw);
#else
    const char* raw = std::getenv("ICHESS_BACKEND_PORT");
    return raw == nullptr ? std::string{} : std::string(raw);
#endif
  }

  int configured_port()
  {
    const std::string configured = configured_port_value();
    if (configured.empty())
    {
      return 8080;
    }

    char* end = nullptr;
    const long parsed = std::strtol(configured.c_str(), &end, 10);
    if (end == configured.c_str() || *end != '\0' || parsed < 1 || parsed > 65535)
    {
      throw std::runtime_error("ICHESS_BACKEND_PORT must be an integer from 1 to 65535.");
    }
    return static_cast<int>(parsed);
  }
} // namespace

int main()
{
  try
  {
    const int port = configured_port();
    Chess::Backend::InMemoryGameApplication application;
    Chess::Backend::LocalSessionAuthenticator authenticator({
      "http://localhost:5173",
      "http://127.0.0.1:5173"
    });
    httplib::Server server;

    Chess::Backend::register_local_session_routes(server, authenticator);
    Chess::Backend::register_http_api(server, authenticator, application);
    if (!server.bind_to_port("127.0.0.1", port))
    {
      std::cerr << "Could not bind the local backend to 127.0.0.1:" << port << '\n';
      return 1;
    }

    std::cout << "Local development backend listening at http://127.0.0.1:" << port
              << " (loopback only; ephemeral sessions and games)\n";
    return server.listen_after_bind() ? 0 : 1;
  }
  catch (const std::exception& exception)
  {
    std::cerr << "Backend startup failed: " << exception.what() << '\n';
    return 1;
  }
}
