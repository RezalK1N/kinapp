"""Petit arbre HTML (bibliothèque standard) pour lire les pages de Lise."""
from html.parser import HTMLParser

VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}


class Node:
    __slots__ = ("tag", "attrs", "children", "parent")

    def __init__(self, tag="", attrs=None, parent=None):
        self.tag, self.attrs, self.parent = tag, attrs or {}, parent
        self.children: list["Node | str"] = []

    def get(self, name: str) -> str:
        return self.attrs.get(name) or ""

    @property
    def classes(self) -> list[str]:
        return self.get("class").split()

    def walk(self):
        """Descendants, dans l'ordre du document."""
        stack = [c for c in reversed(self.children) if isinstance(c, Node)]
        while stack:
            node = stack.pop()
            yield node
            stack.extend(c for c in reversed(node.children) if isinstance(c, Node))

    def find_all(self, *tags: str) -> list["Node"]:
        return [n for n in self.walk() if n.tag in tags]

    def by_id(self, ident: str) -> "Node | None":
        return next((n for n in self.walk() if n.get("id") == ident), None)

    def text(self, skip_class: str = "") -> str:
        """Texte visible, espaces réduits ; `skip_class` = éléments ignorés."""
        parts: list[str] = []

        def visit(node):
            for c in node.children:
                if isinstance(c, str):
                    parts.append(c)
                elif c.tag not in ("script", "style") and not (skip_class and skip_class in c.classes):
                    if c.tag in ("br", "div", "p", "li"):
                        parts.append(" ")
                    visit(c)

        visit(self)
        return " ".join("".join(parts).split())


class _Builder(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = self.cur = Node()

    def handle_starttag(self, tag, attrs):
        node = Node(tag, dict(attrs), self.cur)
        self.cur.children.append(node)
        if tag not in VOID:
            self.cur = node

    def handle_startendtag(self, tag, attrs):
        self.cur.children.append(Node(tag, dict(attrs), self.cur))

    def handle_endtag(self, tag):
        node = self.cur
        while node.parent is not None and node.tag != tag:
            node = node.parent
        if node.parent is not None:  # balise fermante sans ouvrante : ignorée
            self.cur = node.parent

    def handle_data(self, data):
        self.cur.children.append(data)


def parse(html: str) -> Node:
    builder = _Builder()
    builder.feed(html)
    builder.close()
    return builder.root
