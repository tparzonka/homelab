-- Pad DS4 po USB dodaje wlasna karte dzwiekowa (gniazdo sluchawkowe) i WirePlumber
-- robi z niej domyslne wyjscie -> dzwiek Luny znika z TV. Wylaczamy ja.
table.insert(alsa_monitor.rules, {
  matches = { { { "device.name", "matches", "alsa_card.usb-Sony_Interactive_Entertainment*" } } },
  apply_properties = { ["device.disabled"] = true },
})
