//! The play queue: what was asked for, the order it plays in (shuffled or not), where it is, and the rules for
//! moving on. Positions are places in the play order, which is also the order the UI shows.

use rand::seq::SliceRandom;
use serde::{Deserialize, Serialize};

use super::Playable;

/// What happens at the end of a track and of the queue.
#[derive(Clone, Copy, Debug, Default, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum Repeat {
    /// Stop after the last track.
    #[default]
    Off,
    /// Start over after the last track.
    All,
    /// Play the current track again and again (next and previous still move).
    One,
}

/// The queue. `order[p]` is the index into `items` of what plays at position `p`.
#[derive(Clone, Debug, Default)]
pub struct Queue {
    items: Vec<Playable>,
    order: Vec<usize>,
    pos: Option<usize>,
    shuffle: bool,
    repeat: Repeat,
}

impl Queue {
    pub fn new(shuffle: bool, repeat: Repeat) -> Queue {
        Queue { shuffle, repeat, ..Default::default() }
    }

    /// Replaces the queue and returns the position to start at: `start` (an index into `items`) or, without one,
    /// the first item (a random one when shuffling). Shuffled, the start comes first and the rest follows in a
    /// random order.
    pub fn set(&mut self, items: Vec<Playable>, start: Option<usize>) -> Option<usize> {
        self.items = items;
        self.order = (0..self.items.len()).collect();
        if self.items.is_empty() {
            self.pos = None;
            return None;
        }
        let start = start.filter(|s| *s < self.items.len());
        if self.shuffle {
            self.order.shuffle(&mut rand::rng());
            if let Some(s) = start {
                let at = self.order.iter().position(|i| *i == s).unwrap();
                self.order.swap(0, at);
            }
            self.pos = Some(0);
        } else {
            self.pos = Some(start.unwrap_or(0));
        }
        self.pos
    }

    pub fn len(&self) -> usize {
        self.order.len()
    }

    pub fn is_empty(&self) -> bool {
        self.order.is_empty()
    }

    pub fn shuffle(&self) -> bool {
        self.shuffle
    }

    pub fn repeat(&self) -> Repeat {
        self.repeat
    }

    pub fn set_repeat(&mut self, repeat: Repeat) {
        self.repeat = repeat;
    }

    /// The current position.
    pub fn pos(&self) -> Option<usize> {
        self.pos
    }

    pub fn set_pos(&mut self, pos: Option<usize>) {
        self.pos = pos.filter(|p| *p < self.order.len());
    }

    /// What plays at a position.
    pub fn at(&self, pos: usize) -> Option<Playable> {
        self.order.get(pos).map(|i| self.items[*i])
    }

    pub fn current(&self) -> Option<Playable> {
        self.pos.and_then(|p| self.at(p))
    }

    /// The items in play order.
    pub fn in_order(&self) -> Vec<Playable> {
        self.order.iter().map(|i| self.items[*i]).collect()
    }

    /// Switches shuffling. The current item stays current: shuffled, it moves to the front with the rest in a
    /// random order after it; unshuffled, the original order comes back and the position follows the item.
    pub fn set_shuffle(&mut self, on: bool) {
        if on == self.shuffle {
            return;
        }
        self.shuffle = on;
        let current = self.pos.map(|p| self.order[p]);
        self.order = (0..self.items.len()).collect();
        if on {
            self.order.shuffle(&mut rand::rng());
            if let Some(c) = current {
                let at = self.order.iter().position(|i| *i == c).unwrap();
                self.order.swap(0, at);
                self.pos = Some(0);
            }
        } else {
            self.pos = current;
        }
    }

    /// Where playback goes when the track at `pos` ends by itself: the same track with repeat one, the next one,
    /// or after the last one the first again (repeat all) or nowhere (repeat off).
    pub fn after_end(&self, pos: usize) -> Option<usize> {
        if self.order.is_empty() {
            return None;
        }
        match self.repeat {
            Repeat::One => Some(pos),
            _ => self.forward(pos),
        }
    }

    /// Where "next" goes from `pos`: the next track (repeat one doesn't hold it back), after the last one the
    /// first again with repeat all or one, else nowhere.
    pub fn next(&self, pos: usize) -> Option<usize> {
        if self.order.is_empty() {
            return None;
        }
        if pos + 1 < self.order.len() {
            Some(pos + 1)
        } else if self.repeat == Repeat::Off {
            None
        } else {
            Some(0)
        }
    }

    /// Where "previous" goes from `pos` when it doesn't restart the current track: the previous track, before
    /// the first one the last with repeat all or one, else nowhere (the caller restarts the first track).
    pub fn previous(&self, pos: usize) -> Option<usize> {
        if self.order.is_empty() {
            return None;
        }
        if pos > 0 {
            Some(pos - 1)
        } else if self.repeat == Repeat::Off {
            None
        } else {
            Some(self.order.len() - 1)
        }
    }

    fn forward(&self, pos: usize) -> Option<usize> {
        if pos + 1 < self.order.len() {
            Some(pos + 1)
        } else if self.repeat == Repeat::All {
            Some(0)
        } else {
            None
        }
    }
}

/// "Previous" restarts the current track when it has played longer than this (seconds).
pub const RESTART_AFTER: f64 = 3.0;

/// What "previous" does at `position` seconds into the track at `pos`.
pub fn previous_target(q: &Queue, pos: usize, position: f64) -> usize {
    if position > RESTART_AFTER { pos } else { q.previous(pos).unwrap_or(pos) }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn tracks(n: i64) -> Vec<Playable> {
        (1..=n).map(Playable::Track).collect()
    }

    #[test]
    fn plays_in_order_and_stops_at_the_end() {
        let mut q = Queue::new(false, Repeat::Off);
        assert_eq!(q.set(tracks(3), Some(1)), Some(1));
        assert_eq!(q.current(), Some(Playable::Track(2)));
        assert_eq!(q.after_end(1), Some(2));
        assert_eq!(q.after_end(2), None);
        assert_eq!(q.next(2), None);
        assert_eq!(q.in_order(), tracks(3));
    }

    #[test]
    fn empty_queue_goes_nowhere() {
        let mut q = Queue::new(true, Repeat::All);
        assert_eq!(q.set(vec![], None), None);
        assert_eq!(q.current(), None);
        assert_eq!(q.after_end(0), None);
        assert_eq!(q.next(0), None);
        assert_eq!(q.previous(0), None);
    }

    #[test]
    fn start_out_of_range_starts_at_the_first() {
        let mut q = Queue::new(false, Repeat::Off);
        assert_eq!(q.set(tracks(3), Some(7)), Some(0));
    }

    #[test]
    fn repeat_all_wraps_both_ways() {
        let mut q = Queue::new(false, Repeat::All);
        q.set(tracks(3), None);
        assert_eq!(q.after_end(2), Some(0));
        assert_eq!(q.next(2), Some(0));
        assert_eq!(q.previous(0), Some(2));
    }

    #[test]
    fn repeat_one_repeats_on_its_own_but_next_and_previous_move() {
        let mut q = Queue::new(false, Repeat::One);
        q.set(tracks(3), None);
        assert_eq!(q.after_end(1), Some(1));
        assert_eq!(q.after_end(2), Some(2));
        assert_eq!(q.next(1), Some(2));
        assert_eq!(q.next(2), Some(0));
        assert_eq!(q.previous(1), Some(0));
    }

    #[test]
    fn previous_restarts_after_three_seconds() {
        let mut q = Queue::new(false, Repeat::Off);
        q.set(tracks(3), Some(1));
        assert_eq!(previous_target(&q, 1, 3.5), 1);
        assert_eq!(previous_target(&q, 1, 2.9), 0);
        // At the first track without repeat, previous restarts it.
        assert_eq!(previous_target(&q, 0, 1.0), 0);
        q.set_repeat(Repeat::All);
        assert_eq!(previous_target(&q, 0, 1.0), 2);
        assert_eq!(previous_target(&q, 0, 10.0), 0);
    }

    #[test]
    fn shuffle_puts_the_start_first_and_keeps_every_item() {
        let mut q = Queue::new(true, Repeat::Off);
        for _ in 0..20 {
            assert_eq!(q.set(tracks(10), Some(6)), Some(0));
            assert_eq!(q.current(), Some(Playable::Track(7)));
            let mut seen = q.in_order();
            seen.sort_by_key(|p| match p {
                Playable::Track(id) | Playable::Episode(id) => *id,
            });
            assert_eq!(seen, tracks(10));
        }
    }

    #[test]
    fn shuffle_actually_shuffles() {
        let mut q = Queue::new(true, Repeat::Off);
        let mut orders = std::collections::HashSet::new();
        for _ in 0..10 {
            q.set(tracks(8), None);
            orders.insert(q.in_order());
        }
        assert!(orders.len() > 1, "ten shuffles of eight items all came out the same");
    }

    #[test]
    fn switching_shuffle_keeps_the_current_item() {
        let mut q = Queue::new(false, Repeat::Off);
        q.set(tracks(10), Some(4));
        q.set_shuffle(true);
        assert_eq!(q.pos(), Some(0));
        assert_eq!(q.current(), Some(Playable::Track(5)));
        q.set_pos(Some(3));
        let current = q.current();
        q.set_shuffle(false);
        assert_eq!(q.in_order(), tracks(10));
        assert_eq!(q.current(), current);
        // Switching to what it already is changes nothing.
        let before = q.in_order();
        q.set_shuffle(false);
        assert_eq!(q.in_order(), before);
    }

    #[test]
    fn shuffle_with_repeat_all_wraps_through_the_shuffled_order() {
        let mut q = Queue::new(true, Repeat::All);
        q.set(tracks(4), Some(2));
        let order = q.in_order();
        let mut pos = 0;
        let mut played = vec![q.at(pos).unwrap()];
        for _ in 0..4 {
            pos = q.after_end(pos).unwrap();
            played.push(q.at(pos).unwrap());
        }
        assert_eq!(&played[..4], &order[..]);
        assert_eq!(played[4], order[0]);
    }

    #[test]
    fn set_pos_ignores_positions_past_the_end() {
        let mut q = Queue::new(false, Repeat::Off);
        q.set(tracks(2), None);
        q.set_pos(Some(5));
        assert_eq!(q.pos(), None);
        assert_eq!(q.at(5), None);
    }
}
