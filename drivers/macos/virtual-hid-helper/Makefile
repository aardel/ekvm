KARABINER_ROOT := ../../../third_party/karabiner-driverkit-virtualhiddevice

.PHONY: all clean run-probe

all:
	xcodegen generate
	xcodebuild -configuration Release -alltargets SYMROOT="$(CURDIR)/build"

clean:
	rm -rf ekvm-virtual-hid-helper.xcodeproj
	rm -rf build

run-probe:
	sudo ./build/Release/ekvm-virtual-hid-helper probe
