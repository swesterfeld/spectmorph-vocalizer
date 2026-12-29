all: env-convert smscript-oversample
%: %.cc
	$(CXX) -std=c++17 -o $@ $< `pkg-config --cflags --libs spectmorph glib-2.0` -I../src -O2 -Wall -g
