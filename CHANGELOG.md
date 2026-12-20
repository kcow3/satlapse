# Changelog

## Unreleased

- **Steady light:** brightness and colour no longer jump from frame to frame. On by default for new
  timelapses, and a switch in the Studio for all of them (`--no-steady` on the command line).
- **Smoother transitions:** fades now run the whole time between frames, in even steps, and are on by
  default. The date stays readable: it switches halfway instead of fading.
- **See it sharper:** a link in Compare that opens the same place in Esri World Imagery Wayback,
  a free website with much sharper pictures to swipe between.
- **Move box here:** after you move the map away from the box, one click brings the box to the
  middle of the map.
- **Czech:** the whole app in Czech, with an EN / CZ switch at the top right. It starts in your
  browser's language, and place search answers in it too.

## 0.1.0 (2026-12-19)

The first release.

- **Make timelapses of any place** from free imagery: Sentinel-2 (10 m, 2017 to today) or
  Landsat (30 m, 1984 to today). No account or key is needed.
- **Preview before you download:** passes found, likely clear frames, download size and time.
- **Cloud screening and frame review:** keep or drop any frame by hand, and see why each one
  was left out.
- **Monthly and yearly blends** that combine clear pixels into one picture, and a season filter.
- **Five views:** natural colour, infrared, plant health, water and built-up, each with a
  plain-language explanation.
- **Before/after compare** between any two frames.
- **Export** as MP4, WebP, GIF or a ZIP of frames, with an optional title card, smooth
  transitions and speed control. Every frame carries its date and the imagery credit.
- **Help where you need it:** a short guide on the first visit, "?" buttons that explain the choices,
  and a hint on every button.
- **Command line:** `satlapse estimate` and `satlapse run`.

Known limits:

- Tested on Windows 11 only. macOS and Linux should work.
- A pixel is 10 m (Sentinel-2) or 30 m (Landsat), so single houses and streets look soft.
- The cloud check does not catch thin haze. Untick hazy frames by hand.
- Landsat from mid-2003 to 2012 can show faint stripes, most visible on water, and open water
  changes colour around 2013. Both come from the source imagery.
- The Built-up view also shows dry, bare ground as red.
