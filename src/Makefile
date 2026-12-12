PROGS = smscript mkplan mxmlparse testhsh retune-dump

all: $(PROGS)

smscript: smscript.cc retune.hh pyin.hh
	$(CXX) -o smscript smscript.cc `pkg-config --cflags --libs spectmorph glib-2.0` -O2 -Wall -g

mkplan: mkplan.cc pyin.hh retune.hh retunebench.hh retunealgos.hh pitchmodel.hh
	$(CXX) -o mkplan mkplan.cc `pkg-config --cflags --libs spectmorph glib-2.0` -O2 -Wall -g

retune-dump: retune-dump.cc pyin.hh retune.hh retunebench.hh retunealgos.hh pitchmodel.hh
	$(CXX) -o retune-dump retune-dump.cc `pkg-config --cflags --libs spectmorph glib-2.0` -O2 -Wall -g -std=c++17

mxmlparse: mxmlparse.cc
	$(CXX) -o mxmlparse mxmlparse.cc -O2 -Wall -g -std=c++20

clean:
	rm -f $(PROGS) testsmscript

.PHONY: check
check: testsmscript
	./testsmscript

testsmscript: ../tests/test_smscript.cc smscript.cc
	$(CXX) -o $@ ../tests/test_smscript.cc `pkg-config --cflags --libs spectmorph glib-2.0` -O2 -Wall -g
