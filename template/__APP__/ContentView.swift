import SwiftUI

func next(_ count: Int) -> Int { count + 1 }

struct ContentView: View {
    @AppStorage("count") private var count = 0

    var body: some View {
        VStack(spacing: 24) {
            Text("Count \(count)").font(.largeTitle).accessibilityIdentifier("count")
            Button("Add") { count = next(count) }.buttonStyle(.borderedProminent).accessibilityIdentifier("add")
        }
    }
}
