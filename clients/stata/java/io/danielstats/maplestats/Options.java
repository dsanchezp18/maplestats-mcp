package io.danielstats.maplestats;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;

/**
 * Stata options as a tool's arguments: `series_names(FXUSDCAD) recent(12)`.
 *
 * <p>Option text has no types, so the tool's input schema decides whether a value is sent as
 * text, a number, true or false, or a list.
 */
public final class Options {
    private Options() {}

    /** Each option's name and raw text; an option without parentheses has null. */
    public static Map<String, String> parse(String options) {
        Map<String, String> out = new LinkedHashMap<>();
        int at = 0;
        while (at < options.length()) {
            if (Character.isWhitespace(options.charAt(at))) {
                at++;
                continue;
            }
            int start = at;
            while (at < options.length() && isNameCharacter(options.charAt(at))) {
                at++;
            }
            String name = options.substring(start, at);
            if (name.isEmpty()) {
                throw syntax(Text.of("invalid option near: ", "option non valide près de : ") + options.substring(at));
            }
            String value = null;
            if (at < options.length() && options.charAt(at) == '(') {
                int close = closing(options, at);
                value = options.substring(at + 1, close).trim();
                at = close + 1;
            }
            if (out.containsKey(name)) {
                throw syntax("option " + name + Text.of("() given twice", "() indiquée deux fois"));
            }
            out.put(name, value);
        }
        return out;
    }

    private static MapleStatsException syntax(String message) {
        return new MapleStatsException(MapleStatsException.SYNTAX, message);
    }

    private static boolean isNameCharacter(char c) {
        return c == '_' || Character.isLetterOrDigit(c);
    }

    /** Where the parenthesis opened at `open` closes, skipping quoted text. */
    private static int closing(String text, int open) {
        int depth = 0;
        int at = open;
        while (at < text.length()) {
            int quoted = quotedEnd(text, at);
            if (quoted > at) {
                at = quoted;
                continue;
            }
            char c = text.charAt(at);
            depth += c == '(' ? 1 : c == ')' ? -1 : 0;
            if (depth == 0) {
                return at;
            }
            at++;
        }
        throw syntax(Text.of("parentheses do not match in the options", "parenthèses mal appariées dans les options"));
    }

    /** The end of the "..." or `"..."' that starts at `at`, or `at` when none does. */
    private static int quotedEnd(String text, int at) {
        boolean compound = text.startsWith("`\"", at);
        if (!compound && text.charAt(at) != '"') {
            return at;
        }
        String close = compound ? "\"'" : "\"";
        int end = text.indexOf(close, at + (compound ? 2 : 1));
        return end < 0 ? at : end + close.length();
    }

    /** The text without the quotes around it, when one pair encloses all of it. */
    public static String unquote(String text) {
        String trimmed = text.trim();
        if (trimmed.isEmpty() || quotedEnd(trimmed, 0) != trimmed.length()) {
            return trimmed;
        }
        int width = trimmed.startsWith("`\"") ? 2 : 1;
        return trimmed.substring(width, trimmed.length() - width);
    }

    /** Words separated by blanks, with or without commas; quotes keep a phrase together. */
    static List<String> words(String text) {
        List<String> out = new ArrayList<>();
        int at = 0;
        while (at < text.length()) {
            if (Character.isWhitespace(text.charAt(at)) || text.charAt(at) == ',') {
                at++;
                continue;
            }
            int end = quotedEnd(text, at);
            boolean quoted = end > at;
            while (!quoted && end < text.length() && !Character.isWhitespace(text.charAt(end))) {
                end++;
            }
            String word = text.substring(at, end);
            out.add(quoted ? unquote(word) : word.replaceAll(",+$", ""));
            at = end;
        }
        return out;
    }

    /** Arguments as option text, the reverse of `arguments`: `, series_names(FXUSDCAD)`. */
    public static String write(Map<String, Object> arguments) {
        StringBuilder out = new StringBuilder(arguments.isEmpty() ? "" : ",");
        arguments.forEach((name, value) -> {
            List<String> words = new ArrayList<>();
            boolean flat = value instanceof List && Json.array(value).stream()
                    .noneMatch(item -> item instanceof Map || item instanceof List);
            if (flat) {
                for (Object item : Json.array(value)) {
                    String word = Json.text(item);
                    boolean plain = !(item instanceof String) || Json.array(value).size() == 1 && word.matches("\\S+");
                    words.add(plain ? word : "\"" + word + "\"");
                }
            } else {
                words.add(value instanceof String ? (String) value : Json.write(value));
            }
            out.append(' ').append(name).append('(').append(String.join(" ", words)).append(')');
        });
        return out.toString();
    }

    /** The arguments a tool takes, typed by its input schema. */
    public static Map<String, Object> arguments(Map<String, String> options, Map<String, Object> schema) {
        Map<String, Object> properties = Json.object(schema.get("properties"));
        Map<String, Object> out = new LinkedHashMap<>();
        options.forEach((name, text) -> {
            if (!properties.isEmpty() && !properties.containsKey(name)) {
                throw syntax("option " + name + Text.of("() is not an argument of this tool; it takes: ",
                        "() n'est pas un argument de cet outil, qui accepte : ")
                        + String.join(", ", properties.keySet()) + periods(name, properties.keySet()));
            }
            out.put(name, convert(name, text, variants(properties.get(name), schema)));
        });
        for (Object required : Json.array(schema.get("required"))) {
            if (!out.containsKey(Json.text(required))) {
                throw syntax("option " + required + Text.of("() required", "() requise"));
            }
        }
        return out;
    }

    /** last(), from() and to() belong to table, vector and boc: what this tool calls them. */
    private static String periods(String name, Set<String> properties) {
        if (!Set.of("last", "from", "to").contains(name)) {
            return "";
        }
        List<String> own = new ArrayList<>();
        properties.stream().filter(property -> property.matches(".*(latest|recent|last|start|end|since|from|until|year|date).*"))
                .forEach(property -> own.add(property + "()"));
        return own.isEmpty() ? "" : Text.of("\nIts periods are chosen with: ", "\nSes périodes se choisissent avec : ")
                + String.join(", ", own);
    }

    /** The forms a property may take: itself, or each one of its anyOf, references followed. */
    static List<Map<String, Object>> variants(Object property, Map<String, Object> schema) {
        List<Map<String, Object>> out = new ArrayList<>();
        Map<String, Object> node = Json.object(property);
        String reference = Json.text(node.get("$ref"));
        if (reference.startsWith("#/$defs/")) {
            node = Json.object(Json.object(schema.get("$defs")).get(reference.substring(8)));
        }
        if (node.get("anyOf") instanceof List) {
            Json.array(node.get("anyOf")).forEach(choice -> out.addAll(variants(choice, schema)));
        } else {
            out.add(node);
        }
        return out;
    }

    private static Object convert(String name, String text, List<Map<String, Object>> variants) {
        Set<String> types = new LinkedHashSet<>();
        Object items = null;
        for (Map<String, Object> variant : variants) {
            types.add(Json.text(variant.get("type")));
            items = variant.containsKey("items") ? variant.get("items") : items;
        }
        if (text == null) {
            if (types.contains("boolean")) {
                return true;
            }
            throw syntax("option " + name + Text.of("() needs a value", "() doit avoir une valeur"));
        }
        boolean structured = types.contains("array") || types.contains("object");
        if (structured && (text.startsWith("[") || text.startsWith("{"))) {
            try {
                return Json.parse(text);
            } catch (IllegalArgumentException error) {
                throw syntax("option " + name + "(): " + error.getMessage());
            }
        }
        if (types.contains("array") && !types.contains("string")) {
            Set<String> itemTypes = new LinkedHashSet<>();
            itemTypes.add(Json.text(Json.object(items).get("type")));
            List<Object> list = new ArrayList<>();
            boolean numbers = itemTypes.contains("integer") || itemTypes.contains("number");
            words(numbers ? text.replace(',', ' ') : text).forEach(word -> list.add(scalar(word, itemTypes)));
            return list;
        }

        // Text or a list: blanks may belong to the text (New Brunswick), so a list needs quotes.
        if (types.contains("array") && text.matches("(?s)[\"`].*") && words(text).size() > 1) {
            return new ArrayList<Object>(words(text));
        }
        return scalar(unquote(text), types);
    }

    private static Object scalar(String text, Set<String> types) {
        if (types.contains("boolean") && text.matches("(?i)true|false|1|0")) {
            return text.equalsIgnoreCase("true") || text.equals("1");
        }

        // Statistics Canada writes its vectors as v2062815.
        if (types.contains("integer") && !types.contains("string") && text.matches("[vV][0-9]+")) {
            return scalar(text.substring(1), types);
        }
        if (types.contains("integer") || types.contains("number")) {
            try {
                Object number = Json.parse(text);
                return number instanceof Number ? number : text;
            } catch (IllegalArgumentException error) {
                return text;
            }
        }
        return text;
    }
}
