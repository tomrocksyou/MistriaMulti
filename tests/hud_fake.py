from gml_subset import GStruct, GmlError

ALIGN = GStruct(LeftIn=0, RightIn=1, Center=2, TopIn=3, BottomIn=4, Middle=5, RightOut=6, LeftOut=7, TopOut=8)
LAYERS = GStruct(WorldSpace=0, Hud=1, Standard=2, ScreenFader=3, AboveFader=4, Popup=5)


class FakeAnchor:
    def __init__(self, interp=None, extras=None):
        self.extras = extras or {}
        self.interp = interp
        self.nodes = []
        self.broken = False
        self.broken_nine = False
        self.struct = None
        self.rebuild()

    def rebuild(self, free=True):
        for n in self.nodes:
            n["freed"] = n["freed"] or free
            n["stale"] = True
        fields = dict(screen_canvas=GStruct(freed=False), text=self.text, nine_slice=self.nine_slice, wrap_for_local=lambda t: t,
                      get_text_font=lambda: 0, popup_is_open=lambda: False,
                      positional=lambda parent: self.make(parent, None, None, "positional"), width_for_text_container=lambda text, pad: len(text) * 6 + pad)
        fields.update(self.extras)
        self.struct = GStruct(**fields)
        if self.interp is not None:
            self.interp.builtins["ANCHOR"] = self.struct

    def text(self, parent, z=None, layer=None):
        if self.broken:
            raise GmlError("ANCHOR.text failed")
        return self.make(parent, z, layer, "text")

    def nine_slice(self, parent, z=None, layer=None):
        if self.broken_nine:
            raise GmlError("ANCHOR.nine_slice failed")
        return self.make(parent, z, layer, "nine_slice")

    def make(self, parent, z, layer, kind):
        node = GStruct(freed=False, stale=False, text="", color=16777215, alpha=1, x=0, y=0, z=z, layer=layer, align=None,
                       kind=kind, parent=parent, enabled=True, size=None, sprites=None, tap=None)

        def setter(field, make=lambda *a: a[0]):
            def f(*a):
                node[field] = make(*a)
                return node
            return f
        node["set_text"] = setter("text")
        node["set_key"] = setter("key")
        node["set_lut"] = setter("lut")
        node["set_color"] = setter("color")
        node["set_alpha"] = setter("alpha")
        node["set_align"] = setter("align", lambda h, v: (h, v))
        node["set_xy"] = setter("pos", lambda x, y: (x, y))
        node["set_x"] = setter("x")
        node["set_size"] = setter("size", lambda w, h: (w, h))
        node["set_sprites_from_key"] = setter("sprites")
        node["set_sprite"] = setter("sprite")
        node["set_enabled"] = setter("enabled")
        node["set_tap_callback"] = setter("tap")
        self.nodes.append(node)
        return node

    def live(self, color=None):
        return [n["text"] for n in self.nodes if not n["freed"] and n["alpha"] == 1 and n["z"] == 900]

    def main(self, text):
        found = [n for n in self.nodes if not n["freed"] and n["z"] == 900 and n["text"] == text]
        return found[-1] if found else None
