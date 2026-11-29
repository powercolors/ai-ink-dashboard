package main

import (
	"strings"
	"testing"
)

func TestWindowChangesAreScoped(t *testing.T) {
	for _, s := range []string{"L:A_N:application_PC:TS_ID:com.lab126.reader", "L:C_N:topBar_ID:" + appID, "L:A_N:dialog_ID:" + appID} {
		if next, own := ownWindowTitle(s); own || next != s {
			t.Fatal("modified another window")
		}
	}
	s := "L:A_N:application_PC:TS_ID:" + appID + "_O:U"
	next, own := ownWindowTitle(s)
	if !own || !strings.Contains(next, "PC:N") || !strings.Contains(next, "O:ULR") {
		t.Fatal("fullscreen or rotation mask missing")
	}
	if twice, _ := ownWindowTitle(next); twice != next {
		t.Fatal("metadata change not idempotent")
	}
}
