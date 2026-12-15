#include <cstdint>
#include <vector>

// The margin is one cell wider than the light cone of the input.
extern "C" void evolve(uint8_t* cells, int width, int height, int steps) {
    std::vector<uint8_t> alternate(width * height);
    auto* current = cells;
    auto* next = alternate.data();
    const int margin = steps + 1;
    for (int i = 0; i < steps; ++i) {
        int edge = margin - i - 1;
        for (int y = edge; y < height - edge; ++y) {
            const auto* up = current + (y - 1) * width;
            const auto* row = up + width;
            const auto* down = row + width;
            auto* output = next + y * width;
            for (int x = edge; x < width - edge; ++x) {
                int n = up[x-1] + up[x] + up[x+1] + row[x-1] + row[x+1]
                      + down[x-1] + down[x] + down[x+1];
                output[x] = (n == 3) | ((n == 2) & row[x]);
            }
        }
        std::swap(current, next);
    }
    if (current != cells) {
        std::copy(current, current + width * height, cells);
    }
}
