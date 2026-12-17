% plot_flat_band  Check the kagome bands a third way and draw the figure.
%
% Reads two files written by `make check` in the folder above:
%   build/bands_path.csv     the three bands along Gamma - K - M - Gamma (C program)
%   build/hexagon_state.csv  one localised flat-band state (C++ program)
%
% It does two things.
%   1. An independent check. At every point of the path it builds the 2 x 3 Bloch
%      incidence matrix B(k), forms A(k) = B(k)' * B(k) - 2 I, and lets MATLAB's own
%      eigenvalue routine `eig` diagonalise it. The C program never calls an
%      eigenvalue routine (it uses a closed formula), so agreement between the two
%      is a real test and not the same calculation done twice.
%   2. The figure: the band structure with every band and point labelled, and the
%      localised state drawn on the lattice.
%
% Run from this folder:  plot_flat_band

here = fileparts(mfilename('fullpath'));
bands = readtable(fullfile(here, '..', 'build', 'bands_path.csv'), 'TextType', 'string');
state = readtable(fullfile(here, '..', 'build', 'hexagon_state.csv'));

%% 1. Independent check with eig
fromC = sort([bands.flat, bands.lower, bands.upper], 2);
fromEig = zeros(height(bands), 3);
for row = 1:height(bands)
    k1 = bands.k1(row);
    k2 = bands.k2(row);
    % Row 1: the A site ends the three bonds of its own cell.
    % Row 2: the B site ends bond 0 of its cell, bond 1 of the next cell along the
    %        first direction, and bond 2 of the next cell along the second.
    B = [1, 1, 1; 1, exp(1i * k1), exp(1i * k2)];
    A = B' * B - 2 * eye(3);            % B' is the conjugate transpose
    fromEig(row, :) = sort(real(eig(A))).';
end
largestDifference = max(abs(fromC - fromEig), [], 'all');
fprintf('points on the path:                    %d\n', height(bands));
fprintf('largest |closed form - eig|:           %.3e\n', largestDifference);
fprintf('lowest eigenvalue found by eig:        %.12f\n', min(fromEig, [], 'all'));
fprintf('spread of the flat band found by eig:  %.3e\n', max(fromEig(:, 1)) - min(fromEig(:, 1)));
assert(largestDifference < 1e-9, 'The closed form and eig disagree.');

%% 2. Figure
% Energies of H = -t A in units of t: E / t = -lambda.
energyFlat = -bands.flat;
energyUpper = -bands.lower;    % -(1 - |f|) = |f| - 1, touches the flat band at Gamma
energyLower = -bands.upper;    % -(1 + |f|)

% Where each segment of the path starts, for the tick marks.
segmentStart = [true; bands.segment(2:end) ~= bands.segment(1:end - 1)];
tickAt = [bands.distance(segmentStart); bands.distance(end)];
kPoint = find(segmentStart, 2, 'last');
kPoint = kPoint(1);                      % first row of the K - M segment is the K point

blue = [0.00, 0.45, 0.70];
red = [0.84, 0.37, 0.00];
grey = [0.55, 0.55, 0.55];

figureHandle = figure('Color', 'w', 'Position', [100, 100, 1100, 460], 'Visible', 'off');
layout = tiledlayout(figureHandle, 1, 2, 'TileSpacing', 'compact', 'Padding', 'compact');

% Left panel: the bands.
axesBands = nexttile(layout);
hold(axesBands, 'on');
plot(axesBands, bands.distance, energyFlat, 'Color', red, 'LineWidth', 2.2);
plot(axesBands, bands.distance, energyUpper, 'Color', blue, 'LineWidth', 1.6);
plot(axesBands, bands.distance, energyLower, 'Color', blue, 'LineWidth', 1.6, 'LineStyle', '--');
xline(axesBands, tickAt(2:3), 'Color', grey, 'LineWidth', 0.6);
plot(axesBands, bands.distance(kPoint), energyUpper(kPoint), 'ko', 'MarkerFaceColor', 'k', 'MarkerSize', 5);
plot(axesBands, [tickAt(1), tickAt(end)], [2, 2], 'ko', 'MarkerFaceColor', 'w', 'MarkerSize', 6);
text(axesBands, tickAt(2) + 0.25, 2.28, 'flat band, E = 2t at every k', 'Color', red, 'FontSize', 11);
text(axesBands, tickAt(2) + 0.25, 0.75, 'E = t(|f| - 1)', 'Color', blue, 'FontSize', 11);
text(axesBands, tickAt(2) + 0.25, -3.3, 'E = -t(|f| + 1)', 'Color', blue, 'FontSize', 11);
text(axesBands, bands.distance(kPoint) + 0.15, -1.0, 'Dirac point (f = 0)', 'FontSize', 10);
text(axesBands, tickAt(1) + 0.15, 2.3, 'bands touch at \Gamma', 'FontSize', 10);
hold(axesBands, 'off');
xlim(axesBands, [tickAt(1), tickAt(end)]);
ylim(axesBands, [-4.4, 2.8]);
xticks(axesBands, tickAt);
xticklabels(axesBands, {'\Gamma', 'K', 'M', '\Gamma'});
ylabel(axesBands, 'energy E / t');
title(axesBands, 'Kagome bands of H = -tA', 'FontWeight', 'normal');
box(axesBands, 'on');

% Right panel: the localised state. Kagome sites are the middles of honeycomb
% bonds; two of them are neighbours when they are half a lattice spacing apart.
axesState = nexttile(layout);
hold(axesState, 'on');
x = state.x;
y = state.y;
for first = 1:numel(x)
    for second = first + 1:numel(x)
        if abs(hypot(x(first) - x(second), y(first) - y(second)) - 0.5) < 1e-6
            plot(axesState, x([first, second]), y([first, second]), 'Color', [0.8, 0.8, 0.8], 'LineWidth', 1);
        end
    end
end
isZero = state.amplitude == 0;
isPlus = state.amplitude > 0;
isMinus = state.amplitude < 0;
plot(axesState, x(isZero), y(isZero), 'o', 'Color', grey, 'MarkerFaceColor', 'w', 'MarkerSize', 6);
plot(axesState, x(isPlus), y(isPlus), 'o', 'Color', red, 'MarkerFaceColor', red, 'MarkerSize', 13);
plot(axesState, x(isMinus), y(isMinus), 'o', 'Color', blue, 'MarkerFaceColor', blue, 'MarkerSize', 13);
text(axesState, x(isPlus), y(isPlus), '+', 'Color', 'w', 'FontWeight', 'bold', ...
    'HorizontalAlignment', 'center', 'FontSize', 11);
text(axesState, x(isMinus), y(isMinus), char(8722), 'Color', 'w', 'FontWeight', 'bold', ...
    'HorizontalAlignment', 'center', 'FontSize', 11);
centre = [mean(x(~isZero)), mean(y(~isZero))];
text(axesState, centre(1), centre(2), {'amplitudes', '+1, -1 in turn'}, ...
    'HorizontalAlignment', 'center', 'FontSize', 9);
text(axesState, min(x), max(y) + 0.28, 'open circles: amplitude 0', 'Color', grey, 'FontSize', 10);
hold(axesState, 'off');
axis(axesState, 'equal');
axis(axesState, 'off');
title(axesState, 'One flat-band state: an electron trapped on a hexagon', 'FontWeight', 'normal');

output = fullfile(here, '..', 'figures', 'kagome_flat_band.png');
exportgraphics(figureHandle, output, 'Resolution', 200);
close(figureHandle);
fprintf('figure written to figures/kagome_flat_band.png\n');
