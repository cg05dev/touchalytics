package com.project.touchalytics.session;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

import org.junit.Test;

/** Bad IDs are rejected on the device before any network call (Req 4.2.1, TC-DL-01). */
public class UserIdInputTest {
    @Test
    public void acceptsPositiveIntegers() {
        UserIdInput in = UserIdInput.parse(" 12 ");
        assertTrue(in.isValid());
        assertEquals(12, in.userId);
        assertEquals(Integer.MAX_VALUE, UserIdInput.parse("2147483647").userId);
    }

    @Test
    public void rejectsEmptyZeroNegativeNonNumericAndOverflow() {
        for (String bad : new String[]{null, "", "  ", "0", "000", "-3", "abc", "1.5", "1e3", "+4", "2147483648"}) {
            UserIdInput in = UserIdInput.parse(bad);
            assertFalse(String.valueOf(bad), in.isValid());
            assertEquals(0, in.userId);
        }
    }
}
