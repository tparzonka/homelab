-- Kiosk Luny: dzwiek zawsze przez HDMI (TV). Bez tego WirePlumber wybiera
-- "Analog Stereo Duplex" (wyzszy priorytet, wyjscie analogowe nie ma detekcji jacka).
table.insert(alsa_monitor.rules, {
  matches = { { { "device.name", "equals", "alsa_card.pci-0000_00_1f.3" } } },
  apply_properties = { ["device.profile"] = "output:hdmi-stereo" },
})
