package io.danielstats.maplestats;

import java.nio.charset.Charset;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Deque;
import java.util.HashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** The links of a web page, with the list and the heading that each stands under. */
final class Html {
    private static final Pattern TAG = Pattern.compile(
            "<!--.*?-->|<(script|style)\\b.*?</\\1\\s*>|<(/?)([a-zA-Z][a-zA-Z0-9]*)((?:[^>\"']|\"[^\"]*\"|'[^']*')*)>",
            Pattern.DOTALL | Pattern.CASE_INSENSITIVE);
    private static final Pattern ATTRIBUTE =
            Pattern.compile("([^\\s=/\"'>]+)(?:\\s*=\\s*(?:\"([^\"]*)\"|'([^']*)'|([^\\s\"'>]+)))?");
    private static final Pattern ENTITY = Pattern.compile("&(?:#([0-9]{1,7})|#[xX]([0-9a-fA-F]{1,6})|([a-zA-Z]+));?");
    private static final Set<String> EMPTY = Set.of("area", "base", "br", "col", "embed", "hr", "img", "input", "link",
            "meta", "param", "source", "track", "wbr");
    private static final Map<String, Integer> NAMES = names();

    private Html() {}

    private static Map<String, Integer> names() {
        Map<String, Integer> out = new HashMap<>();
        String latin = "nbsp iexcl cent pound curren yen brvbar sect uml copy ordf laquo not shy reg macr deg plusmn sup2 sup3"
                + " acute micro para middot cedil sup1 ordm raquo frac14 frac12 frac34 iquest Agrave Aacute Acirc Atilde Auml"
                + " Aring AElig Ccedil Egrave Eacute Ecirc Euml Igrave Iacute Icirc Iuml ETH Ntilde Ograve Oacute Ocirc Otilde"
                + " Ouml times Oslash Ugrave Uacute Ucirc Uuml Yacute THORN szlig agrave aacute acirc atilde auml aring aelig"
                + " ccedil egrave eacute ecirc euml igrave iacute icirc iuml eth ntilde ograve oacute ocirc otilde ouml divide"
                + " oslash ugrave uacute ucirc uuml yacute thorn yuml";
        int code = 160;
        for (String name : latin.split(" ")) {
            out.put(name, code++);
        }
        out.putAll(Map.of("amp", 38, "lt", 60, "gt", 62, "quot", 34, "apos", 39));
        out.putAll(Map.of("rsquo", 0x2019, "lsquo", 0x2018, "ldquo", 0x201C, "rdquo", 0x201D, "ndash", 0x2013, "mdash", 0x2014,
                "hellip", 0x2026, "euro", 0x20AC, "oelig", 0x153, "OElig", 0x152));
        return out;
    }

    /** The text that character references such as &amp;eacute; stand for. */
    static String unescape(String text) {
        Matcher found = ENTITY.matcher(text);
        StringBuilder out = new StringBuilder();
        while (found.find()) {
            Integer code = found.group(1) != null ? Integer.valueOf(found.group(1))
                    : found.group(2) != null ? Integer.valueOf(found.group(2), 16) : NAMES.get(found.group(3));
            String character = code == null || code == 0 || !Character.isValidCodePoint(code) ? found.group()
                    : new String(Character.toChars(code));

            // Browsers read 128 to 159 as Windows characters.
            if (code != null && code >= 128 && code < 160) {
                character = new String(new byte[] {code.byteValue()}, Charset.forName("windows-1252"));
            }
            found.appendReplacement(out, Matcher.quoteReplacement(character));
        }
        return found.appendTail(out).toString();
    }

    /** One link: its attributes, its text, and the class of its list and the heading before that list. */
    static final class Link {
        final Map<String, String> attributes;
        final StringBuilder text = new StringBuilder();
        boolean listed;
        String listClass = "";
        String heading = "";

        Link(Map<String, String> attributes) {
            this.attributes = attributes;
        }

        String get(String name) {
            return attributes.getOrDefault(name, "");
        }
    }

    private static final class Element {
        final String name;
        String classes = "";

        // The last <h4> closed inside this element, and the one before this element began.
        String heading = "";
        String before = "";
        final StringBuilder text = new StringBuilder();

        Element(String name) {
            this.name = name;
        }
    }

    private static Map<String, String> attributes(String source) {
        Map<String, String> out = new HashMap<>();
        Matcher found = ATTRIBUTE.matcher(source);
        while (found.find()) {
            String value = found.group(2) != null ? found.group(2) : found.group(3) != null ? found.group(3) : found.group(4);
            out.put(found.group(1).toLowerCase(Locale.ROOT), value == null ? "" : unescape(value));
        }
        return out;
    }

    static List<Link> links(String page) {
        List<Link> out = new ArrayList<>();
        Deque<Element> open = new ArrayDeque<>();
        open.push(new Element(""));
        Link link = null;
        Matcher tag = TAG.matcher(page);
        int at = 0;
        while (tag.find()) {
            String text = unescape(page.substring(at, tag.start()));
            at = tag.end();
            if (link != null) {
                link.text.append(text.strip());
            }
            open.peek().text.append(text);
            if (tag.group(3) == null) {
                continue;
            }
            String name = tag.group(3).toLowerCase(Locale.ROOT);
            if (!tag.group(2).isEmpty()) {
                if (open.stream().noneMatch(element -> element.name.equals(name))) {
                    continue;
                }
                Element closed = open.pop();
                while (!closed.name.equals(name)) {
                    open.peek().text.append(closed.text);
                    closed = open.pop();
                }
                open.peek().text.append(closed.text);
                if (name.equals("h4")) {
                    open.peek().heading = closed.text.toString();
                }
                if (name.equals("a")) {
                    link = null;
                }
                continue;
            }
            Map<String, String> attributes = attributes(tag.group(4));
            if (name.equals("a")) {
                link = new Link(attributes);
                for (Element element : open) {
                    if (element.name.equals("ol")) {
                        link.listed = true;
                        link.listClass = element.classes;
                        link.heading = element.before;
                        break;
                    }
                }
                out.add(link);
            }
            if (!EMPTY.contains(name) && !tag.group(4).endsWith("/")) {
                Element element = new Element(name);
                element.classes = attributes.getOrDefault("class", "");
                element.before = open.peek().heading;
                open.push(element);
            }
        }
        return out;
    }
}
