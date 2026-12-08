// SPDX-License-Identifier: AGPL-3.0-or-later
import type { Meta, StoryObj } from '@storybook/nextjs';
import { expect, within } from 'storybook/test';
import { readLines, type ShownLine, StructuredLines } from './StructuredLines';

const meta: Meta<typeof StructuredLines> = { title: 'Play/Structured lines', component: StructuredLines };
export default meta;
type Story = StoryObj<typeof StructuredLines>;

const TAVERN = [
  'Narrator: The lights flicker over the bar.',
  'Mags (to Wren): "Last orders."',
  'Wren (to Mags, whispers): "Not yet."',
  'Mags pours another tankard.',
  'Wren drinks deeply.',
].join('\n');

/**
 * A message in the structured form, read as the story renders it under Mags: narration, her words as a
 * bubble tagged with whom they're to, Wren's whisper captioned with his name, and each action credited.
 */
export const FromAMessage: Story = {
  args: { speaker: 'Mags', lines: readLines(TAVERN, ['Mags', 'Wren']) ?? [] },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText('The lights flicker over the bar.')).toBeInTheDocument();
    await expect(canvasElement.querySelectorAll('blockquote')).toHaveLength(2);
    await expect(canvas.getByText('to Wren')).toBeInTheDocument();
    await expect(canvas.getByText('Wren · whispers, to Mags')).toBeInTheDocument();
    // The speaker's own action drops her name (the header says who) and starts with a capital.
    await expect(canvas.getByText('Pours another tankard.')).toBeInTheDocument();
    // Another's action keeps the name, with the icon for its kind.
    await expect(canvas.getByLabelText('Drinks')).toBeInTheDocument();
  },
};

/**
 * An action told by its possessive (build60's live run, 2026-11-24: "she set down her cup and it wasn't action
 * tagged"): an action box with its actor's name once, in her own message too.
 */
export const APossessiveAction: Story = {
  args: {
    speaker: 'Delphine Halloway',
    lines:
      readLines("Delphine Halloway's spine stiffens further.\nDelphine Halloway sets down the cup with deliberate care.", [
        'Delphine Halloway',
        'Bram Holloway',
      ]) ?? [],
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText('Delphine Halloway')).toBeInTheDocument();
    await expect(canvas.getByText("'s spine stiffens further.")).toBeInTheDocument();
    await expect(canvas.getByText('Sets down the cup with deliberate care.')).toBeInTheDocument();
    await expect(canvasElement.querySelectorAll('p.border')).toHaveLength(2);
  },
};

/** A screen block the narrator wrote a line at a time (build60's live run, 2026-11-24): one screen, its lines kept. */
export const AScreenBlock: Story = {
  args: {
    speaker: 'Narrator',
    lines:
      readLines(
        [
          "Narrator: The paper is official-looking, stamped with the city's seal.",
          'Narrator: [screen: Watch Report]',
          'Narrator: CASE FILE: HALLOWAY, O. - MISSING PERSON',
          'Narrator: LAST SEEN: LANTERN STEPS, DOCK DISTRICT',
          'Narrator: [/screen]',
        ].join('\n'),
        [],
      ) ?? [],
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText('Watch Report')).toBeInTheDocument();
    await expect(canvasElement.querySelector('pre')?.textContent).toBe(
      'CASE FILE: HALLOWAY, O. - MISSING PERSON\nLAST SEEN: LANTERN STEPS, DOCK DISTRICT',
    );
    await expect(canvas.queryByText('[screen: Watch Report]')).not.toBeInTheDocument();
  },
};

/**
 * Someone the party knows only by sight (the operator, 2026-11-25: "NPCs should have generic descriptions unless
 * the player knows their name"): the stored lines name Delphine Halloway; her caption, the target and the text
 * show "the hooded woman" until a PC learns it.
 */
export const AStrangerByDescription: Story = {
  args: {
    speaker: 'Narrator',
    naming: [{ name: 'Delphine Halloway', unnamed_as: 'the hooded woman', known: false }],
    lines: [
      { kind: 'narrate', text: 'Delphine sets down her cup.' },
      { kind: 'say', speaker: 'Delphine Halloway', target: 'Quentin Ashford', manner: 'speak', text: 'Sit.' },
      { kind: 'say', speaker: 'Quentin Ashford', target: 'Delphine Halloway', manner: 'speak', text: 'Gladly.' },
    ],
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText('The hooded woman sets down her cup.')).toBeInTheDocument();
    await expect(canvas.getByText('The hooded woman · to Quentin Ashford')).toBeInTheDocument();
    await expect(canvas.getByText('Quentin Ashford · to the hooded woman')).toBeInTheDocument();
    await expect(canvas.queryByText(/Delphine/u)).not.toBeInTheDocument();
  },
};

/**
 * A stranger's name said aloud stays as said in the bubble: it was heard (run105e's down-the-silverrun, 2026-12-08:
 * "One-eyed Jask takes no prisoners" was shown as "One-eyed a one-eyed river pirate…"); the caption still describes.
 */
export const AStrangerNamingHimself: Story = {
  args: {
    speaker: 'Narrator',
    naming: [{ name: 'Redeye Jask', unnamed_as: 'a one-eyed river pirate', known: false }],
    lines: [
      { kind: 'say', speaker: 'Redeye Jask', target: null, manner: 'speak', text: 'One-eyed Jask takes no prisoners!' },
    ],
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText('One-eyed Jask takes no prisoners!')).toBeInTheDocument();
    await expect(canvas.getByText('A one-eyed river pirate')).toBeInTheDocument();
  },
};

const MANNERS: ShownLine[] = [
  { kind: 'say', speaker: 'Osk', target: null, manner: 'speak', text: 'Hold the line.' },
  { kind: 'say', speaker: 'Osk', target: 'Wren', manner: 'whisper', text: 'Watch the door.' },
  { kind: 'say', speaker: 'Osk', target: null, manner: 'shout', text: 'Down!' },
  { kind: 'say', speaker: 'Osk', target: 'Command', manner: 'vox', text: 'Contact, east stair.' },
  { kind: 'say', speaker: 'Osk', target: null, manner: 'voxcast', text: 'All squads, fall back.' },
];

/** Every manner of speech, each styled apart: speak, whisper, shout, vox and voxcast. */
export const Manners: Story = {
  args: { speaker: 'Osk', lines: MANNERS },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvasElement.querySelectorAll('blockquote')).toHaveLength(5);
    await expect(canvas.getByText('whispers, to Wren')).toBeInTheDocument();
    await expect(canvas.getByText('shouts')).toBeInTheDocument();
    await expect(canvas.getByText('vox, to Command')).toBeInTheDocument();
    await expect(canvas.getByText('voxcast')).toBeInTheDocument();
  },
};
