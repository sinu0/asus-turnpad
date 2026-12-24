# Other laptops and devices

This page is for hardware nobody has confirmed yet: an ASUS laptop other than the ProArt PX13 and P16, a StudioBook with a knob, or a SpaceMouse other than the SpacePilot Pro. A touchpad without a printed ring needs none of this: use [Touchpad mode](GUIDE.md#touchpad-mode).

## An ASUS laptop with a DialPad

What differs between the models is the size and place of the ring and, rarely, the address of the light. Both work without changes in the code.

1. **[Install](README.md#install)** Turnpad and restart the computer. The driver looks in `laptop_touchpad_dialpad_layouts.csv` for a [layout](#layouts): first for your touchpad in your laptop, then for the touchpad alone, because one laptop model comes with different ones, then for the laptop's name alone. When nothing fits, it starts with `proartp16`.
2. **Say whether a ring is printed.** On an ASUS laptop that is not in the list, the app asks this at its first start (later: *Driver › Set up…*). With *Yes*, the last page has *Calibrate now*. With *No*, it suggests Touchpad mode.
3. **Calibrate:** *Calibration › Guided calibration › Start*. Trace the outer ring once with one finger, lift it, then trace the edge of the centre button. Try the dial, then press *Keep* or *Revert*. Closing the app reverts too.
4. **Corner:** when holding the symbol in the top-right corner does nothing, change the width and height under *Corner activation icon* on the same page.
5. **[Tell us](#sharing-a-working-model)** whether it works.

*Reset geometry* on the same page goes back to the layout's values.

**The app offers no DialPad mode?** The driver knows a DialPad by the touchpad's name in `/proc/bus/input/devices`: `ASUE`, `ELAN`, `ASUP`, `ASUF`, `ASCE`, `ASCF` or `ASCP`, followed by `Touchpad`. The name counts only on ASUS laptops and on touchpads or models in the list, because ELAN makes touchpads for others too. Please report another name.

**The light in the corner stays off?** The touchpad may need the other I2C address: the driver uses `0x38` for `ASUF1416`, `ASUF1205` and `ASUF1204`, and `0x15` for all others. This is fixed in the code (`device_addr` in `driver/hardware.py`), so please report it. The dial works without the light.

## Layouts

A layout has the name of a laptop, but the same ring is on many models. What counts is how it looks. `LAYOUT_NAME=zenbookpro14 bash install.sh` sets one by hand; with a package, calibrate instead.

| Name | Ring | Picture |
| --- | --- | --- |
| `asusvivobook16x` | Not nested | ![](images/Asus-Vivobook-16-x.png) |
| `proartp16` | Nested | ![](images/Asus-ProArt-P16.png) |
| `proartp16-3014` | As `proartp16`, but about 4 mm further up and to the left. For the ProArt P16 with the touchpad `093A:3014`; measured on one laptop | As above |
| `zenbookpro14` | Nested | ![](images/Asus-Zenbook-Pro-14.jpg) |

## The physical ASUS Dial (ProArt StudioBook)

The StudioBook models (H5600, H7600, H7604, W7600) have a knob beside the touchpad instead of a DialPad printed on it. The driver finds the knob when it starts and uses it as the dial: nothing to switch on or calibrate, and the touchpad stays an ordinary touchpad. Touchpad mode and Mouse-only mode, when switched on, replace the knob.

- **Turn:** along the menu or an open list, or the selected function, one step per detent.
- **Press:** choose; in a function its tap action, or back to the menu without one.
- **Hold:** one level back.

Turning is confirmed on an H5600. Reports about other models and about pressing and holding are welcome in [issue #5](https://github.com/sinu0/asus-turnpad/issues/5), with the log. Switch its details on, use the knob, and switch them off again:

```bash
systemctl --user set-environment LOG=DEBUG && systemctl --user restart asus-turnpad
journalctl --user -u asus-turnpad | grep dial-debug
systemctl --user unset-environment LOG && systemctl --user restart asus-turnpad
```

Other projects for the knob: [openwheel](https://github.com/fredaime/openwheel) and [asus-dial-driver](https://github.com/FrancisChung/asus-dial-driver).

## SpaceMouse mode: a 3Dconnexion SpaceMouse

How to use the mode is in [SPACEMOUSE.md](SPACEMOUSE.md); what the buttons of each model do is [there too](SPACEMOUSE.md#other-models). The cap was measured on a SpacePilot Pro only. When another model tilts, twists or pushes the wrong way, change it under *Cap and axes* on the *SpaceMouse* page, and please [tell us](https://github.com/sinu0/asus-turnpad/issues/new/choose) what worked.

The axes there are the device's raw ones: 0, 1, 2 are X, Y, Z and 3, 4, 5 are RX, RY, RZ, before spacenavd's own changes. `spnav_ex` or `spacenavd -d` shows the values. On the SpacePilot Pro, tilting right makes axis 5 grow, tilting towards you axis 3, and twisting clockwise and pushing make axes 4 and 1 fall, so these two are inverted.

## Sharing a working model

Open a [layout request](https://github.com/sinu0/asus-turnpad/issues/new?template=layout-request.yml) with the diagnostic report made after the calibration (*Driver › Copy diagnostic report*) and a photo of the ring, and say whether the light and the corner work. The report holds the laptop model, the touchpad and the measured geometry: enough to add your laptop to the list.
