#pragma once

#include <QtCore/QString>

#include <cstdint>

namespace Storage {
class Account;
} // namespace Storage

namespace Extera::Lastseen {

// Stores the last moment the client itself saw a peer online, per account.
// It is deliberately separate from the server last seen: the value is local,
// it is shown with a "locally observed" mark when the server hides the status.
[[nodiscard]] bool Enabled();
void SetEnabled(bool value);

void Observe(Storage::Account &account, quint64 peerId, int timestamp);
[[nodiscard]] int Observed(Storage::Account &account, quint64 peerId);
void Save(Storage::Account &account);

} // namespace Extera::Lastseen
