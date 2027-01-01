package io.danielstats.maplestats;

import java.io.IOException;
import java.io.InputStreamReader;
import java.io.Reader;
import java.io.StringReader;
import java.io.UncheckedIOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.zip.ZipEntry;
import java.util.zip.ZipException;
import java.util.zip.ZipFile;

/**
 * Statistics Canada's full-table CSV, read one row at a time out of its zip, so that a table of
 * millions of rows takes no more memory than the rows that are kept.
 */
final class Download {
    private Download() {}

    /** Where each column is, in the English file (commas) or the French one (semicolons). */
    static final class Layout {
        final List<String> header;
        final int date;
        final int uom;
        final int uomId;
        final int scale;
        final int scaleId;
        final int vector;
        final int coordinate;
        final int value;
        final int status;
        final int symbol;
        final int terminated;
        final int decimals;
        final int dguid;

        /** The columns of the table's dimensions, in the order of their positions. */
        final List<Integer> dimensions = new ArrayList<>();

        Layout(List<String> header) {
            this.header = header;
            date = 0;
            uom = at("UOM", "UNITÉ DE MESURE");
            uomId = at("UOM_ID", "IDENTIFICATEUR D'UNITÉ DE MESURE");
            scale = at("SCALAR_FACTOR", "FACTEUR SCALAIRE");
            scaleId = at("SCALAR_ID", "IDENTIFICATEUR SCALAIRE");
            vector = at("VECTOR", "VECTEUR");
            coordinate = at("COORDINATE", "COORDONNÉES");
            value = at("VALUE", "VALEUR");
            status = at("STATUS", "STATUT");
            symbol = at("SYMBOL", "SYMBOLE");
            terminated = at("TERMINATED", "TERMINÉ");
            decimals = at("DECIMALS", "DÉCIMALES");
            dguid = header.indexOf("DGUID");
            if (uom < 0 || vector < 0 || coordinate < 0 || value < 0) {
                throw new MapleStatsException(MapleStatsException.TOOL, Text.of(
                        "the file does not have the columns of a Statistics Canada table",
                        "le fichier n'a pas les colonnes d'un tableau de Statistique Canada"));
            }
            for (int i = 1; i < uom; i++) {
                if (i != dguid) {
                    dimensions.add(i);
                }
            }
        }

        private int at(String english, String french) {
            int found = header.indexOf(english);
            return found >= 0 ? found : header.indexOf(french);
        }
    }

    /** Rows of a CSV file; quoted fields may hold the separator, quotes and line breaks. */
    static final class Csv {
        private final Reader in;
        private char separator = ',';
        private boolean first = true;
        private final StringBuilder field = new StringBuilder();

        // Its own buffer: Reader.read() takes a lock for every character of a file of a gigabyte.
        private final char[] buffer = new char[1 << 16];
        private int filled;
        private int position;

        private int read() throws IOException {
            if (position >= filled) {
                filled = in.read(buffer);
                position = 0;
                if (filled <= 0) {
                    filled = 0;
                    return -1;
                }
            }
            return buffer[position++];
        }

        Csv(Reader in) {
            this.in = in;
        }

        /** All the rows of a text that is separated by commas. */
        static List<List<String>> rows(String text) {
            Csv csv = new Csv(new StringReader(text));
            csv.first = false;
            List<List<String>> out = new ArrayList<>();
            try {
                for (List<String> row = csv.next(); row != null; row = csv.next()) {
                    out.add(row);
                }
            } catch (IOException error) {
                throw new UncheckedIOException(error);
            }
            return out;
        }

        /** The next row, or null at the end. */
        List<String> next() throws IOException {
            int c = read();
            if (first && c == '\uFEFF') {
                c = read();
            }
            if (c < 0) {
                return null;
            }
            List<String> row = new ArrayList<>();
            field.setLength(0);
            boolean quoted = false;
            while (c >= 0) {
                if (quoted) {
                    if (c == '"') {
                        c = read();
                        if (c != '"') {
                            quoted = false;
                            continue;
                        }
                    }
                    field.append((char) c);
                } else if (c == '"' && field.length() == 0) {
                    quoted = true;
                } else if (c == separator || first && c == ';') {

                    // The French file's first separator says which one the rest of it uses.
                    separator = (char) c;
                    row.add(field.toString());
                    field.setLength(0);
                } else if (c == '\n') {
                    break;
                } else if (c != '\r') {
                    field.append((char) c);
                }
                c = read();
            }
            row.add(field.toString());
            first = false;
            return row;
        }
    }

    interface Rows {
        void read(Layout layout, Csv rows) throws IOException;
    }

    /** Opens the table's CSV in the zip and hands over its header and the rows after it. */
    static void read(Path zip, String product, Rows reader) throws IOException {
        try (ZipFile file = new ZipFile(zip.toFile())) {
            ZipEntry entry = file.getEntry(product + ".csv");
            if (entry == null) {
                throw new MapleStatsException(MapleStatsException.TOOL, Text.of(
                        "the zip has no " + product + ".csv, so it is not the file of this table",
                        "le zip ne contient pas " + product + ".csv : ce n'est pas le fichier de ce tableau"));
            }
            try (Reader in =
                    new InputStreamReader(file.getInputStream(entry), StandardCharsets.UTF_8)) {
                Csv rows = new Csv(in);
                List<String> header = rows.next();
                if (header == null) {
                    throw new MapleStatsException(MapleStatsException.TOOL,
                            Text.of("the file is empty", "le fichier est vide"));
                }
                reader.read(new Layout(header), rows);
            }
        } catch (ZipException error) {
            throw new MapleStatsException(MapleStatsException.TOOL, Text.of(
                    zip + " is not a whole zip file; download it again",
                    zip + " n'est pas un fichier zip complet ; téléchargez-le de nouveau"));
        }
    }

    /** "2020", "2020-05" or "2019/2020" as the first day of the period, to compare with from() and to(). */
    static String day(String period) {
        String text = period.length() > 4 && period.charAt(4) == '/' ? period.substring(0, 4) : period;
        return text.length() == 4 ? text + "-01-01" : text.length() == 7 ? text + "-01" : text;
    }
}
