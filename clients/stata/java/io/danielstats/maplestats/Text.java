package io.danielstats.maplestats;

/** The command's own messages, in English or French. */
public final class Text {
    /** Set for each command from lang() or the MAPLESTATS_LANG setting. */
    public static boolean french = false;

    private Text() {}

    public static String of(String english, String inFrench) {
        return french ? inFrench : english;
    }
}
