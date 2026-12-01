import tkinter as tk
import unittest

from caption_overlay import CaptionOverlay, GWL_EXSTYLE, USER, WS_EX_TRANSPARENT


class OverlayTests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.addCleanup(self.root.destroy)
        self.subtitle = tk.StringVar(value="샘플 자막")
        self.saved = []
        self.overlay = CaptionOverlay(self.root, self.subtitle, [60, 60, 420, 110], self.saved.append)
        self.root.update()

    def click_through(self):
        return bool(USER.GetWindowLongW(self.overlay.hwnd, GWL_EXSTYLE) & WS_EX_TRANSPARENT)

    def gesture(self, x, y, dx, dy):
        c = self.overlay.canvas
        c.event_generate("<ButtonPress-1>", x=x, y=y)
        c.event_generate("<B1-Motion>", x=x+dx, y=y+dy)
        self.root.update()
        c.event_generate("<ButtonRelease-1>", x=x, y=y)
        self.root.update()

    def test_drag_resize_then_lock_and_restore(self):
        self.assertTrue(self.click_through())
        self.overlay.set_locked(False)
        self.assertFalse(self.click_through())
        self.gesture(20, 20, 35, 20)
        self.assertEqual(self.saved[-1], [95, 80, 420, 110])
        self.gesture(415, 105, 44, 31)
        self.assertEqual(self.saved[-1], [95, 80, 464, 141])
        self.overlay.set_locked(True)
        self.assertTrue(self.click_through())
        self.gesture(10, 10, 40, 10)
        self.assertEqual(len(self.saved), 2)
        self.overlay.destroy()
        self.overlay = CaptionOverlay(self.root, self.subtitle, self.saved[-1], self.saved.append)
        self.root.update()
        self.assertEqual(list(self.overlay.rect()), self.saved[-1])
        self.assertTrue(self.click_through())
        self.subtitle.set("새 자막")
        self.assertEqual(self.overlay.canvas.itemcget(self.overlay.canvas.find_all()[-1], "text"), "새 자막")
